package io.github.jaku00.reflow

import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

class DiscoveryTest {
    private val browser = SearchQuery(Directory.BROWSER," Test ","")
    private val github = SearchQuery(Directory.GITHUB,""," fi ")
    private val matches = """[{"name":"Station","country":"FI","host":"radio.example","codec":"MP3","url":"https://radio.example/live","allowed":true}]"""

    @Test fun browserReviewAndExplicitPlayOnly() {
        val calls = mutableListOf<String>()
        val api = RadioApi { path, body ->
            calls += path
            val obj = JSONObject(body!!)
            when(path) {
                "radio/search" -> {
                    assertEquals("Test",obj.getString("name"))
                    assertEquals("",obj.getString("country"))
                    matches
                }
                "speakers/lg:1/play_relay" -> {
                    assertEquals("https://radio.example/live",obj.getString("value"))
                    """{"id":"lg:1"}"""
                }
                else -> error("Unexpected request")
            }
        }
        val row = api.discover(browser).single()
        assertEquals("radio.example",row.host)
        assertEquals("FI",row.country)
        assertNull(row.restriction)
        assertEquals(listOf("radio/search"),calls)
        api.send("lg:1",row.station)
        assertEquals(listOf("radio/search","speakers/lg:1/play_relay"),calls)
    }

    @Test fun countryListAndOptionalFilter() {
        val api = RadioApi { path, body ->
            assertEquals("radio/github",path)
            assertEquals("FI",JSONObject(body!!).getString("country"))
            assertEquals("",JSONObject(body).getString("name"))
            matches.replace("MP3","Unverified")
        }
        assertNull(api.discover(github).single().restriction)
        assertNull(SearchQuery(Directory.GITHUB,"x","ee").problem)
        assertNull(SearchQuery(Directory.BROWSER,"FM","ee").problem)
    }

    @Test fun invalidInputNeverLeavesPhone() {
        val api = RadioApi { _,_ -> error("Unexpected request") }
        for (q in listOf(SearchQuery(Directory.GITHUB,"Rock",""),
                SearchQuery(Directory.BROWSER,"a","FI"), SearchQuery(Directory.BROWSER,"FM","FIN"),
                SearchQuery(Directory.GITHUB,"x".repeat(81),"FI"))) {
            assertThrows(IllegalArgumentException::class.java) { api.discover(q) }
        }
    }

    @Test fun emptyAndProviderFailures() {
        assertTrue(RadioApi { _,_ -> "[]" }.discover(browser).isEmpty())
        for (code in listOf(429,502)) {
            var attempts = 0
            val api = RadioApi { _,_ -> attempts++; throw GatewayError(code) }
            val failure = assertThrows(GatewayError::class.java) { api.discover(github) }
            assertTrue(searchFailure(failure).contains(if(code==429) "Wait" else "unavailable"))
            assertEquals(1,attempts)
        }
    }

    @Test fun unavailableOrUnsupportedStream() {
        for (r in listOf(matches.replace("MP3","HLS"),matches.replace("true","false"),
                matches.replace("https://radio","https://other"))) {
            assertNotNull(RadioApi { _,_ -> r }.discover(browser).single().restriction)
        }
        assertTrue(playbackFailure(GatewayError(502)).contains("unsupported"))
    }
}
