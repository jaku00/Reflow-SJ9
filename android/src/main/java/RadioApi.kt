package io.github.jaku00.reflow

import org.json.JSONArray
import org.json.JSONObject

// URLs are opaque gateway data. Never open a station URL on the handset.
class Favorite(val name: String, internal val stream: String)

class RadioApi(private val exchange: (String, String?) -> String) {
    fun favorites(): List<Favorite> {
        val rows = JSONArray(exchange("favorites", null))
        require(rows.length() <= 100)
        return List(rows.length()) { index ->
            val item = rows.getJSONObject(index)
            val name = item.getString("name")
            val url = item.getString("url")
            require(name.isNotBlank() && name.length <= 160 && url.length <= 8192)
            Favorite(name, url)
        }
    }

    fun send(id: String, station: Favorite?) {
        require(id.matches(Regex("[a-zA-Z0-9_:.-]{1,180}")) && id != "." && id != "..")
        val payload = JSONObject()
        val action = if (station == null) "stop" else {
            payload.put("name", station.name).put("value", station.stream)
            "play_relay"
        }
        val result = JSONObject(exchange("speakers/$id/$action", payload.toString()))
        check(result.optString("id") == id && !result.has("error"))
    }
}
