package io.github.jaku00.reflow

import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive
import org.json.JSONObject

enum class Transport(val command: String, val label: String) {
    PREVIOUS("previous", "Previous"), PAUSE("pause", "Pause"),
    RESUME("play", "Resume"), NEXT("next", "Next")
}

data class SpotifySession(val id: String, val state: String, val title: String, val artist: String)

val Status.spotify: SpotifySession?
    get() = if (online == true && details["Input"] == "Google Cast" && details["App"] == "Spotify"
        && state in setOf("playing","paused","buffering"))
        SpotifySession(speakerId,state,title,artist) else null

class SpotifyApi(private val read: () -> Status, private val exchange: (String,String?) -> String) {
    // null means Cast is not configured. Only status reads may be retried.
    suspend fun controls(session: SpotifySession): Set<Transport>? {
        require(validSpeakerId(session.id))
        if (JSONObject(exchange("meta",null)).opt("spotify_cast") != true) return null
        if (session.state == "buffering") return emptySet()
        var retries = 0
        while (true) {
            currentCoroutineContext().ensureActive()
            try {
                val response = exchange("speakers/${session.id}/cast_status","{}")
                val items = JSONObject(response).getJSONArray("controls")
                val allowed = List(items.length()) { items.getString(it) }
                return Transport.entries.filterTo(linkedSetOf()) {
                    it.command in allowed && when(it) {
                        Transport.PAUSE -> session.state == "playing"
                        Transport.RESUME -> session.state == "paused"
                        else -> true
                    }
                }
            } catch (e: GatewayError) {
                if (e.code != 429 || retries >= 5) throw e
                delay((250L shl retries++) + kotlin.random.Random.nextLong(150))
            }
        }
    }

    suspend fun send(session: SpotifySession, allowed: Set<Transport>, action: Transport) {
        require(validSpeakerId(session.id) && action in allowed)
        check(read().spotify == session)
        currentCoroutineContext().ensureActive()
        val response = exchange("speakers/${session.id}/cast_${action.command}", "{}")
        JSONObject(response).getJSONArray("controls")
    }
}
