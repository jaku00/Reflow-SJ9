package io.github.jaku00.reflow

import java.io.InputStream
import java.security.MessageDigest
import java.util.Base64

enum class Picture(val label: String) {
    ALBUM("Album cover"), TRACK("Track cover"), ARTIST("Artist photo"), STATION("Station logo")
}

class ArtSlot(val type: Picture, val name: String, val artist: String = "") {
    // Use bounded opaque filenames. Never put a title, path or URL in the filesystem.
    val id: String = MessageDigest.getInstance("SHA-256")
        .digest(listOf(type.name,artist,name).joinToString("\u0000") { it.trim().lowercase() }.toByteArray())
        .joinToString("") { "%02x".format(it) }
}

fun Status.artSlots(): List<ArtSlot> {
    if (online != true || state !in setOf("playing","paused","buffering")) return emptyList()
    val album = details["Album"]
    val station = details["Station"]
    return buildList {
        if (!album.isNullOrBlank()) add(ArtSlot(Picture.ALBUM,album,artist))
        else if (artist.isNotBlank() && title.isNotBlank() && title != station)
            add(ArtSlot(Picture.TRACK,title,artist))
        if (artist.isNotBlank()) add(ArtSlot(Picture.ARTIST,artist))
        if (!station.isNullOrBlank()) add(ArtSlot(Picture.STATION,station))
    }
}

fun InputStream.boundedImage(limit: Int): ByteArray {
    val bytes = readNBytes(limit + 1)
    require(bytes.size in 1..limit)
    return bytes
}

fun embeddedImage(data: String): ByteArray? {
    if (data.length !in 24..1_500_000) return null
    val mime = data.substringBefore(',')
    if (mime != "data:image/jpeg;base64" && mime != "data:image/png;base64") return null
    val bytes = runCatching { Base64.getDecoder().decode(data.substringAfter(',')) }.getOrNull()
        ?: return null
    val magic = if (mime.startsWith("data:image/png")) byteArrayOf(-119,80,78,71,13,10,26,10)
        else byteArrayOf(-1,-40,-1)
    return bytes.takeIf { it.size in 16..1_048_576 && it.take(magic.size).toByteArray().contentEquals(magic) }
}

fun artworkSize(width: Int, height: Int, maxEdge: Int): Pair<Int,Int> {
    require(width in 1..8192 && height in 1..8192 && width.toLong()*height <= 50_000_000L)
    val scale = minOf(1.0, maxEdge.toDouble()/maxOf(width,height))
    return maxOf(1,(width*scale).toInt()) to maxOf(1,(height*scale).toInt())
}
