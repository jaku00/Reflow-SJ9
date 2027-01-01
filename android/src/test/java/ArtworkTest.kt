package io.github.jaku00.reflow

import java.util.Base64
import org.junit.Assert.*
import org.junit.Test

class ArtworkTest {
    @Test fun automaticPicturesRequireGatewayOptIn() {
        fun read(flag: String) = snapshot { path ->
            if (path == "info") """{"name":"Reflow Local","version":"1.8.0"$flag}"""
            else """[{"online":true,"id":"test","play":{"state":"playing"}}]"""
        }
        assertFalse(read("").automaticArt)
        assertTrue(read(""","artwork":true""").automaticArt)
        assertFalse(Status().automaticArt)
    }

    private val song = Status(online=true,state="playing",title="Song",artist="Artist",
        details=mapOf("Album" to "Album","Input" to "Google Cast"))

    @Test fun changingSongKeepsAlbumAndArtist() {
        val targets = song.artSlots()
        assertEquals(listOf(Picture.ALBUM,Picture.ARTIST),targets.map { it.type })
        assertEquals(targets.map { it.id },song.copy(title="Next").artSlots().map { it.id })
        val newArtist = song.copy(artist="Other").artSlots()
        assertNotEquals(targets.first().id,newArtist.first().id)
        assertNotEquals(targets.last().id,newArtist.last().id)
    }

    @Test fun selectionRemainsBoundToOriginalWhilePickerOpen() {
        val selected = song.artSlots().first().id
        val changed = song.copy(details=mapOf("Album" to "New")).artSlots()
        assertNotEquals(selected,changed.first().id)
        assertEquals(selected,ArtSlot(Picture.ALBUM,"album","ARTIST").id)
        assertTrue(selected.matches(Regex("[a-f0-9]{64}")))
    }

    @Test fun radioLogoAndTrackKeysAreDistinct() {
        val radio = song.copy(details=mapOf("Station" to "Radio"))
        val slots = radio.artSlots()
        assertEquals(Picture.TRACK,slots.first().type)
        assertNotEquals(slots.first().id,radio.copy(title="New").artSlots().first().id)
        assertEquals(ArtSlot(Picture.STATION,"Radio").id,slots.last().id)
        assertNotEquals(ArtSlot(Picture.ARTIST,"Radio").id,slots.last().id)
        assertTrue(song.copy(online=false).artSlots().isEmpty())
        assertTrue(song.copy(state="stopped").artSlots().isEmpty())
    }

    @Test fun malformedRemoteAndOversizedImages() {
        val jpeg = "data:image/jpeg;base64,"
        for (value in listOf("https://images.example/private","file:///tmp/x",jpeg+"!!",jpeg+"A".repeat(64),
            jpeg+"A".repeat(1_500_000))) assertNull(embeddedImage(value))
        assertThrows(IllegalArgumentException::class.java) { ByteArray(9).inputStream().boundedImage(8) }
        assertThrows(IllegalArgumentException::class.java) { artworkSize(8192,8192,768) }
        assertThrows(IllegalArgumentException::class.java) { artworkSize(0,100,768) }
        assertEquals(768 to 576,artworkSize(4000,3000,768))
        val png = byteArrayOf(-119,80,78,71,13,10,26,10) + ByteArray(16)
        val encoded = Base64.getEncoder().encodeToString(png)
        assertNull(embeddedImage(jpeg+encoded))
        assertArrayEquals(png,embeddedImage("data:image/png;base64,$encoded"))
    }

    @Test fun noStaleEmbeddedCoverAfterSourceChangeOrDisconnect() {
        val packet = """[{"online":true,"function":14,"play":{"state":"playing","app":"Spotify","art":"data:image/jpeg;base64,abc"}}]"""
        fun read(raw: String) = snapshot { if(it=="info") """{"name":"Reflow Local","version":"1"}""" else raw }
        assertTrue(read(packet).art.isNotEmpty())
        assertTrue(read(packet.replace(":14",":6")).art.isEmpty())
        assertTrue(read(packet.replace("playing","stopped")).art.isEmpty())
        assertTrue(read("[]").art.isEmpty())
    }
}
