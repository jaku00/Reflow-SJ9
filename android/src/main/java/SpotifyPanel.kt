package io.github.jaku00.reflow

import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.*

@Composable
fun SpotifyPanel(api: SpotifyApi, session: SpotifySession?) {
    val context = LocalContext.current
    var launchFailed by remember { mutableStateOf(false) }
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Text(if (session == null) "Spotify" else "Spotify · Google Cast",
            Modifier.weight(1f), color = Color(0xFF81ECCE))
        OutlinedButton({
            launchFailed = runCatching {
                context.packageManager.getLaunchIntentSenderForPackage("com.spotify.music")
                    .sendIntent(context,0,null,null,null)
            }.isFailure
        }) { Text("Open Spotify") }
    }
    if (launchFailed) Text("Could not open Spotify. Check that the app is installed.")
    if (session == null) {
        Text("Start a playlist in Spotify, select your SJ9 in Devices, then return here.",
            style = MaterialTheme.typography.bodyMedium)
    } else key(session,api) {
        CastTransport(api,session)
    }
}

@Composable
private fun CastTransport(api: SpotifyApi, session: SpotifySession) {
    var actions by remember { mutableStateOf(emptySet<Transport>()) }
    var message by remember { mutableStateOf("") }
    var failure by remember { mutableStateOf("") }
    var refresh by remember { mutableIntStateOf(0) }
    var checking by remember { mutableStateOf(true) }
    var sending by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    LaunchedEffect(refresh) {
        checking = true
        actions = emptySet()
        try {
            val available = withContext(Dispatchers.IO) { api.controls(session) }
            actions = available.orEmpty()
            message = when {
                available == null -> "Cast controls are disabled on the gateway. Use Spotify."
                session.state == "buffering" -> "Waiting for playback…"
                available.isEmpty() -> "No controls available for this session."
                else -> ""
            }
        } catch (e: CancellationException) {
            throw e
        } catch (_: Exception) {
            message = "Could not check the Cast session. Use Spotify or check again."
        } finally { checking = false }
    }
    fun send(action: Transport) {
        if (sending || checking || action !in actions) return
        val allowed = actions
        sending = true
        failure = ""
        scope.launch {
            try {
                withContext(Dispatchers.IO) { api.send(session,allowed,action) }
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                failure = "Change unconfirmed. Check Spotify before trying again."
            } finally {
                sending = false
                checking = true
                refresh++
            }
        }
    }
    if (failure.isNotBlank()) Text(failure, color = MaterialTheme.colorScheme.error)
    when {
        sending -> Text("Waiting for Spotify…")
        checking -> Text("Checking Cast controls…")
        actions.isEmpty() -> {
            Text(message)
            if (session.state != "buffering") TextButton({ refresh++ }) { Text("Check Cast again") }
        }
        else -> Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            for (action in actions) {
                val main = action == Transport.PAUSE || action == Transport.RESUME
                Button({ send(action) },Modifier.weight(1f).heightIn(min = 48.dp),
                    contentPadding = PaddingValues(horizontal = 4.dp),
                    colors = if (main) ButtonDefaults.buttonColors() else ButtonDefaults.filledTonalButtonColors()) {
                    Text(action.label)
                }
            }
        }
    }
}
