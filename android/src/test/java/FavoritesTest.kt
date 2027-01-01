package io.github.jaku00.reflow

import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

class FavoritesTest {
    private val url = "https://radio.example/live"
    private val id = 281474976710656L
    private val row = """[{"id":$id,"revision":12345678901234,"name":"FM","url":"$url"}]"""

    @Test fun addEditDeleteWithOriginalRevision() {
        val calls = mutableListOf<String>()
        val api = RadioApi { path, body ->
            calls += path
            val data = JSONObject(body!!)
            when(path) {
                "favorites/add" -> {
                    assertEquals(2,data.length())
                    assertEquals("FM",data.getString("name"))
                    assertEquals(url,data.getString("url"))
                    row
                }
                "favorites/edit" -> {
                    assertEquals(4,data.length())
                    assertEquals(id,data.getLong("id"))
                    assertEquals(12345678901234L,data.getLong("revision"))
                    assertEquals("New",data.getString("name"))
                    assertEquals("$url/new",data.getString("url"))
                    row.replace("FM","New").replace(url,"$url/new").replace("12345678901234","42")
                }
                "favorites/delete" -> {
                    assertEquals(2,data.length())
                    assertEquals(id,data.getLong("id"))
                    assertEquals(42L,data.getLong("revision"))
                    "[]"
                }
                else -> error("Unexpected request")
            }
        }
        val added = api.save(null," FM ",url).single()
        val updated = api.save(added.key,"New","$url/new").single()
        assertTrue(api.delete(updated.key!!).isEmpty())
        assertEquals(listOf("favorites/add","favorites/edit","favorites/delete"),calls)
    }

    @Test fun discoverySaveDoesNotPlay() {
        val calls = mutableListOf<String>()
        val api = RadioApi { path,_ ->
            calls += path
            if(path=="radio/github")
                """[{"name":"FM","url":"$url","country":"FI","host":"radio.example","codec":"Unverified","allowed":true}]"""
            else row
        }
        val station = api.discover(SearchQuery(Directory.GITHUB,"","FI")).single().station
        api.save(station.key,station.name,station.stream)
        assertEquals(listOf("radio/github","favorites/add"),calls)
    }

    @Test fun invalidInputNeverSent() {
        val api = RadioApi { _,_ -> error("Unexpected request") }
        for (u in listOf("file:///example","http://127.0.0.1/x","http://10.1.1.2",
            "https://user@radio.example","http://test.local","https://radio.example:0","$url#fragment")) {
            assertThrows(IllegalArgumentException::class.java) { api.save(null,"FM",u) }
        }
        assertNotNull(favoriteProblem(" ",url))
        assertNotNull(favoriteProblem("A".repeat(81),url))
        assertNull(favoriteProblem("Ääni","http://radio.example:8000/test?direct=true"))
    }

    @Test fun conflictsAndStorageErrorsNeverRetryOrRebase() {
        for(code in listOf(409,503)) {
            var attempts = 0
            val api = RadioApi { _,body ->
                attempts++
                assertEquals(42L,JSONObject(body!!).getLong("revision"))
                throw GatewayError(code)
            }
            val err = assertThrows(GatewayError::class.java) { api.save(FavoriteKey(id,42),"FM",url) }
            assertTrue(favoriteFailure(err).contains(if(code==409) "changed" else "Storage"))
            assertEquals(1,attempts)
        }
    }

    @Test fun malformedKeysCannotBecomeAdds() {
        assertThrows(IllegalArgumentException::class.java) { FavoriteKey(1,0) }
        assertThrows(IllegalArgumentException::class.java) { FavoriteKey(1L shl 53,1) }
        assertThrows(IllegalArgumentException::class.java) {
            RadioApi { _,_ -> row.replace("12345678901234","0") }.favorites()
        }
    }
}
