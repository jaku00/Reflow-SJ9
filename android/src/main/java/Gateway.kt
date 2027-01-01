package io.github.jaku00.reflow

import kotlinx.coroutines.sync.withPermit
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.Proxy
import java.net.URL
import java.io.ByteArrayOutputStream

class Gateway private constructor(val host: String, val port: Int) {
    companion object {
        fun parse(host: String, port: String): Gateway? {
            val parts = host.split('.').map {
                val n = it.toIntOrNull() ?: return null
                if (n !in 0..255 || it != n.toString()) return null
                n
            }
            if (parts.size != 4 || !(parts[0] == 10 ||
                    parts[0] == 172 && parts[1] in 16..31 ||
                    parts[0] == 192 && parts[1] == 168)) return null
            val p = port.toIntOrNull() ?: return null
            if (p !in 1..65535 || port != p.toString()) return null
            return Gateway(host, p)
        }
    }

    private fun request(path: String, body: String?): String {
        val c = URL("http", host, port, "/api/$path").openConnection(Proxy.NO_PROXY) as HttpURLConnection
        try {
            c.instanceFollowRedirects = false
            c.useCaches = false
            c.connectTimeout = 2500
            c.readTimeout = if (body == null) 4000 else 23000
            c.setRequestProperty("Accept", "application/json")
            if (body != null) {
                val bytes = body.toByteArray()
                require(bytes.size <= 8192)
                c.requestMethod = "POST"
                c.doOutput = true
                c.setFixedLengthStreamingMode(bytes.size)
                c.setRequestProperty("Content-Type","application/json")
                c.outputStream.use { it.write(bytes) }
            }
            val code = c.responseCode
            if (code != 200) throw GatewayError(code)
            return c.inputStream.use { stream ->
                val out = ByteArrayOutputStream()
                val block = ByteArray(8192)
                val start = System.nanoTime()
                while (true) {
                    val count = stream.read(block)
                    if (count < 0) break
                    check(out.size() + count <= 2097152 && System.nanoTime() - start < 5_000_000_000L)
                    out.write(block, 0, count)
                }
                out.toString("UTF-8")
            }
        } finally { c.disconnect() }
    }

    private val slots = kotlinx.coroutines.sync.Semaphore(2)

    suspend fun picture(slot: ArtSlot): ByteArray? = slots.withPermit {
        val body = JSONObject().put("kind",slot.type.name).put("name",slot.name)
            .put("artist",slot.artist)
        embeddedImage(JSONObject(request("artwork",body.toString())).optString("image"))
    }

    fun read() = snapshot { request(it,null) }
    val radio = RadioApi(::request)
    val sound = SoundApi(::read, ::request)
    val spotify = SpotifyApi(::read, ::request)
}

data class Status(val version: String = "", val online: Boolean? = null,
    val state: String = "", val title: String = "", val artist: String = "",
    val details: Map<String,String> = emptyMap(), val art: String = "", val speakerId: String = "",
    val volume: Int? = null, val muted: Boolean? = null, val relayStatus: String = "", val automaticArt: Boolean = false)

private fun JSONObject.text(key: String) = (opt(key) as? String).orEmpty().take(180)
    .filterNot { it.isISOControl() || it in '\u202a'..'\u202e' }.trim()

fun snapshot(fetch: (String) -> String): Status {
    val info = JSONObject(fetch("info"))
    require(info.text("name") == "Reflow Local")
    val version = info.text("version").also { require(it.isNotBlank()) }
    val s = runCatching { JSONArray(fetch("speakers")).optJSONObject(0) }
        .getOrElse { return Status(version) } ?: return Status(version, false)
    if (!s.optBoolean("online")) return Status(version, false)
    val input = s.optInt("function", -1)
    val source = listOf("Network (DLNA)", "Bluetooth", "Jack", "AUX", "Optical", "Online services",
        "HDMI", "HDMI ARC", "Spotify input", "Optical 2", "HDMI 2", "HDMI 3", "LG TV",
        "Microphone", "Google Cast", "Optical / ARC", "LG Optical", "USB").getOrNull(input)
        ?: if (input == 200) "Alarm" else "SJ9"
    val play = s.optJSONObject("play") ?: JSONObject()
    val state = when (val reported = play.text("state")) {
        "playing", "paused", "stopped", "buffering", "reconnecting", "error" -> reported
        else -> "unknown"
    }
    val relay = info.optJSONObject("relay")
    val relayStatus = when {
        s.optBoolean("recovering") -> "Reconnecting"
        input != 0 -> ""
        relay?.text("state") == "failed" -> "Stream failed"
        relay?.text("state") == "connecting" -> "Connecting to stream"
        relay?.text("state") == "buffering" && state !in listOf("stopped","paused","error") -> "Relay buffering"
        else -> ""
    }
    val active = state in listOf("playing", "paused", "buffering", "reconnecting")
    val now = info.optJSONObject("now_playing")?.takeIf { active && input == 0 }
    val track = when {
        !active -> JSONObject()
        now != null && now.text("path") != "music_assistant" -> now
        play.text("app") == "Spotify" && (input != 14 || state == "reconnecting") -> JSONObject()
        else -> play
    }
    val station = now?.text("station").orEmpty()
    val details = linkedMapOf("Input" to source, "App" to track.text("app"),
        "Station" to station, "Album" to track.text("album"))
    track.optInt("duration").takeIf { it in 1..86399 }?.let {
        details["Duration"] = "${it/60}:" + (it%60).toString().padStart(2,'0')
    }
    val q = now?.optJSONObject("quality")
    if (now != null) details["Stream"] = when(now.text("path")) {
        "music_assistant" -> "Music Assistant relay"
        "direct" -> "Direct"
        else -> "Radio relay"
    }
    for ((key,label) in mapOf("codec" to "Codec", "bitrate" to "Bitrate",
            "sample_rate" to "Sample rate", "channels" to "Channels")) {
        val item = q?.optJSONObject(key) ?: continue
        val v = item.opt("value") ?: continue
        val display = when(key) {
            "bitrate" -> "$v kbps"
            "sample_rate" -> "$v Hz"
            "channels" -> when(v.toString()) { "1" -> "Mono"; "2" -> "Stereo"; else -> "$v" }
            else -> item.text("value")
        }
        details[label] = listOf(display,item.text("origin")).filter(String::isNotBlank).joinToString(" · ")
    }
    if (q == null || q.length() == 0) details["Quality"] = "Not reported"
    val art = (track.opt("art") as? String).orEmpty().takeIf {
        it.startsWith("data:image/jpeg;base64,") || it.startsWith("data:image/png;base64,")
    }.orEmpty()
    return Status(version,true,state,track.text("title").ifBlank { station.ifBlank { track.text("app").ifBlank { source } } },
        track.text("artist"),details.filterValues(String::isNotBlank),art,s.optString("id"),
        (s.opt("volume") as? Int)?.takeIf { it in 0..100 }, s.opt("muted") as? Boolean, relayStatus,
        info.optBoolean("artwork",false))
}
