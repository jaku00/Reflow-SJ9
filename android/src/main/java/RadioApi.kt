package io.github.jaku00.reflow

import org.json.JSONArray
import org.json.JSONObject

// URLs are opaque gateway data. Never open a station URL on the handset.
class Favorite(val name: String, internal val stream: String, val key: FavoriteKey? = null)

data class FavoriteKey(val id: Long, val revision: Long) {
    init { require(id in 1 until (1L shl 53) && revision in 1 until (1L shl 53)) }
    fun fields() = JSONObject().put("id",id).put("revision",revision)
}

class RadioApi(private val exchange: (String, String?) -> String) {
    fun discover(query: SearchQuery): List<StationResult> {
        require(query.problem == null)
        val body = JSONObject().put("name", query.name).put("country", query.country)
        val rows = JSONArray(exchange(query.provider.path, body.toString()))
        require(rows.length() <= 20)
        return List(rows.length()) { StationResult.parse(rows.getJSONObject(it), query.provider) }
    }

    fun favorites() = parseList(exchange("favorites", null))

    fun save(original: FavoriteKey?, name: String, url: String): List<Favorite> {
        require(favoriteProblem(name,url) == null)
        val fields = (original?.fields() ?: JSONObject()).put("name",name.trim()).put("url",url.trim())
        val path = if (original == null) "favorites/add" else "favorites/edit"
        return parseList(exchange(path, fields.toString()))
    }

    fun delete(original: FavoriteKey) =
        parseList(exchange("favorites/delete", original.fields().toString()))

    private fun parseList(response: String): List<Favorite> {
        val rows = JSONArray(response)
        require(rows.length() <= 100)
        val ids = mutableSetOf<Long>()
        return List(rows.length()) { index ->
            val item = rows.getJSONObject(index)
            val name = item.getString("name")
            val url = item.getString("url")
            require(name.isNotBlank() && name.length <= 160 && url.length <= 8192)
            val key = FavoriteKey(item.getLong("id"),item.getLong("revision"))
            require(ids.add(key.id))
            Favorite(name, url, key)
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
