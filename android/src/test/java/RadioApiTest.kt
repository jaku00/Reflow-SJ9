package io.github.jaku00.reflow

import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

class RadioApiTest {
    private val rows = """[{"id":1,"revision":42,"name":"Rádio","url":"https://radio.example/live?a=1&b=2"}]"""

    @Test fun onlyGatewayReceivesPlayAndStop() {
        val calls = mutableListOf<String>()
        val api = RadioApi { path, body ->
            calls += path
            when (path) {
                "favorites" -> { assertNull(body); rows }
                "speakers/lg:1/play_relay" -> {
                    val json = JSONObject(body!!)
                    assertEquals(2,json.length())
                    assertEquals("Rádio",json.getString("name"))
                    assertEquals("https://radio.example/live?a=1&b=2",json.getString("value"))
                    """{"id":"lg:1","play":{"state":"buffering"}}"""
                }
                "speakers/lg:1/stop" -> { assertEquals("{}",body); """{"id":"lg:1"}""" }
                else -> error("Unexpected request")
            }
        }
        api.send("lg:1",api.favorites().single())
        api.send("lg:1",null)
        assertEquals(listOf("favorites","speakers/lg:1/play_relay","speakers/lg:1/stop"),calls)
    }

    @Test fun refreshReflectsWebChangesAndEmptyList() {
        var reply = "[]"
        val api = RadioApi { _,_ -> reply }
        assertTrue(api.favorites().isEmpty())
        reply = rows
        assertEquals("Rádio",api.favorites().single().name)
        reply = rows.replace("Rádio","Updated")
        assertEquals("Updated",api.favorites().single().name)
        reply = "[]"
        assertTrue(api.favorites().isEmpty())
    }

    @Test fun rejectUnexpectedIdsAndUnconfirmedCommands() {
        var calls = 0
        val api = RadioApi { _,_ -> calls++; """{"id":"other"}""" }
        for (bad in listOf("..","a/b","a?b","a#b","%2f",""))
            assertThrows(IllegalArgumentException::class.java) { api.send(bad,null) }
        assertEquals(0,calls)
        assertThrows(IllegalStateException::class.java) { api.send("sj9",null) }
        assertEquals(1,calls)
    }

    @Test fun failuresNeverReplayCommands() {
        var calls = 0
        val api = RadioApi { _,_ -> calls++; throw java.io.IOException() }
        assertThrows(java.io.IOException::class.java) { api.send("sj9",Favorite("Test","https://radio.example")) }
        assertEquals(1,calls)
    }
}
