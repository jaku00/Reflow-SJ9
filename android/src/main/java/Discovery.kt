package io.github.jaku00.reflow

import org.json.JSONObject
import java.io.IOException
import java.net.URI

class GatewayError(val code: Int) : IOException()

enum class Directory(val label: String, val path: String) {
    BROWSER("Radio Browser", "radio/search"),
    GITHUB("GitHub", "radio/github")
}

class SearchQuery(val provider: Directory, rawName: String, rawCountry: String) {
    val name = rawName.trim()
    val country = rawCountry.trim().uppercase()
    private val length = name.codePointCount(0, name.length)
    val problem = when {
        !rawCountry.trim().matches(Regex("[a-zA-Z]{2}|")) -> "Use two letters, such as FI or EE."
        provider == Directory.GITHUB && country.isEmpty() -> "Choose a country using its two-letter code."
        provider == Directory.BROWSER && length < 2 -> "Enter at least two characters."
        length > 80 || name.any { it.isISOControl() } -> "Use up to 80 printable characters."
        else -> null
    }
}

class StationResult private constructor(
    val station: Favorite, val country: String, val host: String, val codec: String,
    val provider: Directory, val restriction: String?
) {
    companion object {
        fun parse(row: JSONObject, provider: Directory): StationResult {
            val name = row.getString("name")
            val url = row.getString("url")
            val host = row.getString("host")
            val country = row.getString("country")
            val codec = row.getString("codec")
            require(name.isNotBlank() && name.length <= 160 && url.length <= 8192)
            require(country.matches(Regex("[A-Z]{2}|")) && codec.length <= 32)
            require(listOf(name,url,host,codec).none { text ->
                text.any { it.isISOControl() || it in '\u202a'..'\u202e' || it in '\u2066'..'\u2069' }
            })
            val uri = runCatching { URI(url) }.getOrNull()
            val restriction = when {
                uri == null || uri.scheme?.lowercase() !in setOf("http","https") ||
                    uri.userInfo != null || uri.fragment != null || !host.equals(uri.host,true) ->
                    "Invalid stream address."
                row.opt("allowed") != true -> "This gateway does not allow this host."
                codec !in setOf("MP3","AAC","AAC+") &&
                    !(provider == Directory.GITHUB && codec == "Unverified") ->
                    "Unsupported stream format."
                else -> null
            }
            return StationResult(Favorite(name,url),country,host,codec,provider,restriction)
        }
    }
}

fun searchFailure(error: Throwable) = when ((error as? GatewayError)?.code) {
    400 -> "Check the station name and country code."
    429 -> "Too many searches. Wait a few seconds and try again."
    502 -> "Directory unavailable. Try the other source or another country."
    else -> "Search failed. Check your gateway connection and try again."
}

fun playbackFailure(error: Throwable) = when ((error as? GatewayError)?.code) {
    400, 502 -> "Stream unavailable or unsupported. Try another result."
    503 -> "Speaker unavailable. Check its connection."
    else -> "Request failed or timed out. Check playback before retrying."
}
