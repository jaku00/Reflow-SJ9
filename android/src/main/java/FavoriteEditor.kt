package io.github.jaku00.reflow

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.*
import java.net.URI

private val domain = Regex("(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\\.)+[a-z]{2,63}")

// No DNS or stream requests from Android. The gateway revalidates at playback.
private fun publicHost(host: String): Boolean {
    if (domain.matches(host)) return listOf(".local",".lan",".internal",".localhost",".home.arpa")
        .none { host.endsWith(it) }
    val parts = host.split('.').map {
        val n = it.toIntOrNull() ?: return false
        if (n !in 0..255 || it != n.toString()) return false
        n
    }
    if (parts.size != 4) return false
    val (a,b,c) = parts
    return a in 1..223 && a !in setOf(10,127) &&
        !(a == 100 && b in 64..127 || a == 169 && b == 254 || a == 172 && b in 16..31 ||
          a == 192 && (b == 168 || b == 0 && c in setOf(0,2) || b == 88 && c == 99) ||
          a == 198 && (b in 18..19 || b == 51 && c == 100) || a == 203 && b == 0 && c == 113)
}

fun favoriteProblem(rawName: String, rawUrl: String): String? {
    val name = rawName.trim()
    val url = rawUrl.trim()
    if (name.codePointCount(0,name.length) !in 1..80 ||
        name.any { it.isISOControl() || it.category == CharCategory.FORMAT })
        return "Use a station name of 1–80 printable characters."
    val bad = "Enter a public HTTP or HTTPS stream without credentials or fragments."
    if (url.length !in 1..4096 || url.any { it.code !in 33..126 }) return bad
    val uri = runCatching { URI(url) }.getOrNull() ?: return bad
    val host = uri.host?.lowercase() ?: return bad
    if (uri.scheme?.lowercase() !in setOf("http","https") || !publicHost(host) ||
        uri.userInfo != null || uri.fragment != null || uri.rawAuthority.endsWith(":") ||
        uri.port == 0 || uri.port > 65535) return bad
    return null
}

fun favoriteFailure(error: Throwable) = when ((error as? GatewayError)?.code) {
    400 -> "Gateway rejected this entry. Check the station name and URL."
    409 -> "The list changed, the URL is already saved or the list is full. Close and review the refreshed list."
    503 -> "Storage unavailable. Check the gateway data folder and permissions."
    else -> "Change unconfirmed. Check the refreshed list before trying again."
}

@Composable
fun FavoriteEditor(initial: Favorite, api: RadioApi, rows: List<Favorite>?, reachable: Boolean,
                   close: () -> Unit, refresh: () -> Unit, done: (List<Favorite>, String) -> Unit) {
    val key = initial.key
    var name by remember { mutableStateOf(initial.name) }
    var url by remember { mutableStateOf(initial.stream) }
    var deleting by remember { mutableStateOf(false) }
    var pending by remember { mutableStateOf(false) }
    var failure by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    val stale = key != null && rows != null && rows.none { it.key == key }
    val problem = when {
        stale -> "This station changed elsewhere. Close and reopen it to see the latest version."
        deleting -> null
        rows?.any { it.key != key && it.stream == url.trim() } == true -> "This URL is already saved."
        key == null && rows?.size == 100 -> "The list has reached 100 stations."
        else -> favoriteProblem(name,url)
    }
    fun submit() {
        if (pending || problem != null || !reachable) return
        pending = true
        failure = null
        scope.launch {
            try {
                val updated = withContext(Dispatchers.IO) {
                    if (deleting) api.delete(requireNotNull(key)) else api.save(key,name,url)
                }
                done(updated, if (deleting) "Favorite deleted" else "Favorite saved")
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                failure = favoriteFailure(e)
                refresh()
            } finally { pending = false }
        }
    }
    AlertDialog(
        onDismissRequest = { if (!pending) close() },
        title = { Text(when {
            deleting -> "Delete shared favorite?"
            key != null -> "Edit favorite"
            else -> "Add favorite"
        }) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()),verticalArrangement=Arrangement.spacedBy(12.dp)) {
                if (deleting) {
                    Text("Remove “${initial.name}” for everyone using this gateway?")
                } else {
                    OutlinedTextField(name,{ name = it; failure = null },enabled = !pending,
                        label = { Text("Station name") },singleLine = true)
                    OutlinedTextField(url,{ url = it; failure = null },enabled = !pending,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
                        label = { Text("Stream URL") },maxLines = 4)
                    Text("Everyone with gateway access can see saved URLs. Avoid private links and tokens.")
                    if (key != null) TextButton({ deleting = true; failure = null },enabled = !pending && !stale) {
                        Text("Delete favorite",color = MaterialTheme.colorScheme.error)
                    }
                }
                val message = if (!reachable) "Gateway offline" else failure ?: problem
                if (message != null) Text(message,color = MaterialTheme.colorScheme.error)
            }
        },
        confirmButton = {
            Button(::submit, enabled = !pending && reachable && problem == null) {
                Text(if (pending) "Working…" else if (deleting) "Delete" else "Save")
            }
        },
        dismissButton = {
            TextButton({ if (deleting) { deleting = false; failure = null } else close() }, enabled = !pending) {
                Text(if (deleting) "Back" else "Cancel")
            }
        }
    )
}
