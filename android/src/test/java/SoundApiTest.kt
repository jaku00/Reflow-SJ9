package io.github.jaku00.reflow

import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Test

class SoundApiTest {
    private val initial = Status("1",true,speakerId="sj9",volume=19,muted=false)
    private val ack = """{"id":"sj9","volume":99,"muted":false}"""

    @Test fun delayedMuteEventOverridesStaleAcknowledgment() = runBlocking {
        var writes = 0
        var reads = 0
        val api = SoundApi({ initial.copy(muted = ++reads >= 3) }) { path, body ->
            assertEquals("speakers/sj9/mute",path)
            assertEquals("""{"value":true}""",body)
            writes++
            ack
        }
        assertEquals(Outcome.UPDATED,api.apply(initial,Adjustment.Mute(true)))
        assertEquals(1,writes)
    }

    @Test fun boundedVolumeAndExternalChange() = runBlocking {
        for (bad in listOf(-1,101)) assertThrows(IllegalArgumentException::class.java) { Adjustment.Volume(bad) }
        var actual = initial
        var writes = 0
        val api = SoundApi({ actual }) { path, body ->
            assertEquals("speakers/sj9/volume",path)
            assertEquals("""{"value":20}""",body)
            actual = initial.copy(volume=20)
            writes++
            ack
        }
        assertEquals(Outcome.UPDATED,api.apply(initial,Adjustment.Volume(20)))
        assertEquals(Outcome.CHANGED,api.apply(initial,Adjustment.Volume(25)))
        assertEquals(1,writes)
    }

    @Test fun disconnectAndReconnectDoNotReplay() = runBlocking {
        var actual = initial
        var writes = 0
        val api = SoundApi({ actual }) { _,_ ->
            writes++
            actual = Status()
            ack
        }
        assertEquals(Outcome.UNCONFIRMED,api.apply(initial,Adjustment.Volume(22)))
        assertEquals(Outcome.CHANGED,api.apply(initial,Adjustment.Mute(true)))
        actual = initial.copy(muted=true)
        assertEquals(Outcome.CHANGED,api.apply(initial,Adjustment.Volume(22)))
        assertEquals(1,writes)
    }

    @Test fun rejectionIsNotRetried() {
        var writes = 0
        val api = SoundApi({initial}) { _,_ -> writes++; """{"error":"rejected"}""" }
        assertThrows(IllegalStateException::class.java) {
            runBlocking { api.apply(initial,Adjustment.Mute(true)) }
        }
        assertEquals(1,writes)
    }

    @Test fun stationAndPlaybackTransitions() {
        fun read(state:String, level:Int = 19) = snapshot {
            if(it=="info") """{"name":"Reflow Local","version":"1","now_playing":{"station":"FM"}}"""
            else """[{"id":"sj9","online":true,"volume":$level,"muted":true,"function":0,"play":{"state":"$state"}}]"""
        }
        assertEquals("FM",read("buffering").details["Station"])
        assertEquals("Buffering",read("buffering").playbackLabel)
        assertEquals("Playback error",read("error").playbackLabel)
        assertEquals("Stopped",read("stopped").playbackLabel)
        assertNull(read("stopped").details["Station"])
        assertEquals(19,read("playing").volume)
        assertEquals(true,read("playing").muted)
        assertNull(read("playing",101).volume)
    }
}
