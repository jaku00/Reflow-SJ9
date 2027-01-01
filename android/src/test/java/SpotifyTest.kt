package io.github.jaku00.reflow

import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Test

class SpotifyTest {
    private val info = """{"name":"Reflow Local","version":"1.7.1"}"""
    private val device = """[{"id":"sj9","online":true,"function":14,"play":{"app":"Spotify","state":"playing","title":"Test","artist":"Artist","album":"Album","duration":180}}]"""
    private val enabled = """{"spotify_cast":true}"""
    private val all = """{"controls":["previous","pause","play","next","unknown"]}"""
    private fun read(raw: String = device) = snapshot { if(it=="info") info else raw }
    private val current = read().spotify!!

    @Test fun detectOnlyActiveSpotifyCast() {
        assertEquals("Artist",current.artist)
        assertEquals("Album",read().details["Album"])
        assertEquals("3:00",read().details["Duration"])
        assertEquals("Spotify",read(device.replace("Test","")).title)
        assertNull(read(device.replace("Spotify","Other")).spotify)
        assertNull(read(device.replace(":14",":8")).spotify)
        assertNull(read(device.replace("playing","stopped")).spotify)
        assertNull(read(device.replace("playing","reconnecting")).spotify)
        assertNull(read("[]").spotify)
    }

    @Test fun disabledAndUnsupported() = runBlocking {
        val noPin = SpotifyApi({read()}) { path,_ ->
            assertEquals("meta",path)
            """{"spotify_cast":false}"""
        }
        assertNull(noPin.controls(current))
        val api = SpotifyApi({read()}) { path,_ ->
            if(path=="meta") enabled else """{"controls":[]}"""
        }
        assertTrue(api.controls(current)!!.isEmpty())
        assertTrue(api.controls(current.copy(state="buffering"))!!.isEmpty())
    }

    @Test fun supportedRoutesAndSingleCommand() = runBlocking {
        for (action in Transport.entries) {
            val state = if(action == Transport.RESUME) "paused" else "playing"
            val live = read(device.replace("playing",state))
            val session = live.spotify!!
            val calls = mutableListOf<String>()
            val api = SpotifyApi({live}) { path,body ->
                calls += path
                if(path=="meta") enabled else {
                    assertEquals("{}",body)
                    all
                }
            }
            val allowed = api.controls(session)!!
            assertEquals(3,allowed.size)
            assertFalse((if(state=="playing") Transport.RESUME else Transport.PAUSE) in allowed)
            api.send(session,allowed,action)
            assertEquals(listOf("meta","speakers/sj9/cast_status","speakers/sj9/cast_${action.command}"),calls)
        }
    }

    @Test fun reconnectReadsOnlyAndBusyStatusRetries() = runBlocking {
        var count = 0
        val api = SpotifyApi({read()}) { path,_ ->
            when(path) {
                "meta" -> enabled
                "speakers/sj9/cast_status" -> if(++count==1) throw GatewayError(429) else all
                else -> error("Unexpected playback command")
            }
        }
        assertTrue(Transport.PAUSE in api.controls(current)!!)
        assertNull(read("[]").spotify)
        assertTrue(Transport.PAUSE in api.controls(read().spotify!!)!!)
        assertEquals(3,count)
    }

    @Test fun neverReplayOrSendStaleCommands() {
        var count = 0
        var live = read()
        val api = SpotifyApi({live}) { _,_ -> count++; throw GatewayError(429) }
        fun skip(allowed: Set<Transport>) = runBlocking { api.send(current,allowed,Transport.NEXT) }
        assertThrows(IllegalArgumentException::class.java) { skip(emptySet()) }
        val allowed = setOf(Transport.NEXT)
        assertThrows(GatewayError::class.java) { skip(allowed) }
        live = read("[]")
        assertThrows(IllegalStateException::class.java) { skip(allowed) }
        live = read(device.replace("Test","Changed"))
        assertThrows(IllegalStateException::class.java) { skip(allowed) }
        assertEquals(1,count)
    }
}
