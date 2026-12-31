package io.github.jaku00.reflow

import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive
import org.json.JSONObject

fun validSpeakerId(id: String) = id.matches(Regex("[a-zA-Z0-9_:.-]{1,180}")) && id != "." && id != ".."

sealed class Adjustment(val action: String, val value: Any) {
    class Volume(level: Int) : Adjustment("volume", level) {
        init { require(level in 0..100) }
    }
    class Mute(enabled: Boolean) : Adjustment("mute", enabled)

    fun matches(status: Status) = when (this) {
        is Volume -> status.volume == value
        is Mute -> status.muted == value
    }
}

enum class Outcome(val message: String) {
    UPDATED(""),
    CHANGED("Speaker changed. Check the latest settings."),
    UNCONFIRMED("Change unconfirmed. Check the speaker."),
    FAILED("Request failed. Refreshing speaker status.")
}

class SoundApi(
    private val read: () -> Status,
    private val exchange: (String, String?) -> String
) {
    // Recheck the values shown when the user made the choice. Never retry a write.
    suspend fun apply(before: Status, change: Adjustment): Outcome {
        val id = before.speakerId
        require(validSpeakerId(id) && before.online == true && before.volume != null && before.muted != null)
        val live = read()
        if (live.online != true || live.speakerId != id || live.volume != before.volume ||
            live.muted != before.muted) return Outcome.CHANGED
        if (change.matches(live)) return Outcome.UPDATED
        currentCoroutineContext().ensureActive()
        val reply = JSONObject(exchange("speakers/$id/${change.action}",
            JSONObject().put("value", change.value).toString()))
        check(reply.optString("id") == id && !reply.has("error"))
        // A mute event may arrive later than the POST acknowledgment.
        repeat(3) { index ->
            if (index > 0) kotlinx.coroutines.delay(350)
            val actual = read()
            if (actual.online != true || actual.speakerId != id) return Outcome.UNCONFIRMED
            if (change.matches(actual)) return Outcome.UPDATED
        }
        return Outcome.UNCONFIRMED
    }
}

val Status.playbackLabel: String get() = listOf(
    if (state == "error") "Playback error" else state.replaceFirstChar { it.uppercase() },
    relayStatus
).filter { it.isNotBlank() }.distinct().joinToString(" · ")
