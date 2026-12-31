package io.github.jaku00.reflow

import org.json.JSONArray
import org.json.JSONObject

// URLs are opaque gateway data. Never open a station URL on the handset.
class Favorite(val name: String, internal val stream: String)

class RadioApi(private val exchange: (String, String?) -> String) {
    fun discover(query: SearchQuery): List<StationResult> {
        require(query.problem == null)
        val body = JSONObject().put("name", query.name).put("country", query.country)
        val rows = JSONArray(exchange(query.provider.path, body.toString()))
        require(rows.length() <= 20)
        return List(rows.length()) { StationResult.parse(rows.getJSONObject(it), query.provider) }
    }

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
        require(validSpeakerId(id))
        val payload = JSONObject()
        val action = if (station == null) "stop" else {
            payload.put("name", station.name).put("value", station.stream)
            "play_relay"
        }
        val result = JSONObject(exchange("speakers/$id/$action", payload.toString()))
        check(result.optString("id") == id && !result.has("error"))
    }
}
