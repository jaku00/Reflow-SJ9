package io.github.jaku00.reflow

import org.junit.Assert.*
import org.junit.Test

class GatewayTest {
    private val info = """{"name":"Reflow Local","version":"1.7.1"}"""
    private val cast = """[{"online":true,"function":14,"volume":19,"play":{"app":"Spotify","artist":"Artist","title":"Test","state":"playing","duration":171,"art":"https://example.org/a.jpg"}}]"""
    private val radio = """{"name":"Reflow Local","version":"1","now_playing":{"station":"Station","title":"Song","quality":{"bitrate":{"value":128,"origin":"estimated"},"channels":{"value":2,"origin":"detected"}}}}"""
    private fun read(s: String, i: String = info) = snapshot { if(it=="info") i else s }

    @Test fun privateOnly() {
        for(ip in listOf("127.0.0.1","169.254.1.1","8.8.8.8","172.32.0.1","10.0.0.01","10.0.0.256","10.0.0.1@evil","10.1.1.1/path","localhost","::1"))
            assertNull(Gateway.parse(ip,"8085"))
        for(ip in listOf("10.0.1.2","172.16.0.2","192.168.1.2"))
            assertEquals(8085,Gateway.parse(ip,"8085")?.port)
        for(p in listOf("0","65536","-1","80/path",""))
            assertNull(Gateway.parse("10.0.0.1",p))
    }

    @Test fun offlineAndRecovery() {
        assertFalse(read("[]").online!!)
        assertEquals("",read("""[{"online":false}]""").title)
        assertNull(snapshot { if(it=="info") info else error("timeout") }.online)
        assertTrue(read(cast).online!!)
    }

    @Test fun castWinsAndNoExternalArt() {
        val s = read(cast,radio)
        assertEquals("Test",s.title)
        assertEquals("2:51",s.details["Duration"])
        assertEquals("",s.art)
        assertEquals("Not reported",s.details["Quality"])
        assertEquals("HDMI",read(cast.replace(":14",":6")).title)
        assertEquals("",read(cast.replace("playing","stopped")).artist)
    }

    @Test fun radioQuality() {
        val s = read(cast.replace(":14",":0"),radio)
        assertEquals("Song",s.title)
        assertEquals("128 kbps · estimated",s.details["Bitrate"])
        assertEquals("Stereo · detected",s.details["Channels"])
    }

    @Test(expected=IllegalArgumentException::class)
    fun wrongService() { read(cast,"{}") }
}
