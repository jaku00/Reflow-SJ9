package io.github.jaku00.reflow

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import kotlinx.coroutines.*

@Composable
fun DiscoveryDialog(api: RadioApi, reachable: Boolean, canPlay: Boolean,
                    close: () -> Unit, save: (Favorite) -> Unit, play: (Favorite) -> Unit) {
    var provider by remember { mutableStateOf(Directory.BROWSER) }
    var name by remember { mutableStateOf("") }
    var country by remember { mutableStateOf("") }
    var loading by remember { mutableStateOf(false) }
    var selected by remember { mutableStateOf<StationResult?>(null) }
    var results by remember { mutableStateOf<List<StationResult>?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()
    val query = SearchQuery(provider,name,country)
    fun reset() { results = null; error = null; selected = null }
    fun back() { if (selected == null) close() else selected = null }

    Dialog(onDismissRequest = ::back, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        val focus = LocalFocusManager.current
        Surface(Modifier.safeDrawingPadding().imePadding().padding(12.dp).widthIn(max = 540.dp)
            .fillMaxWidth().fillMaxHeight(.95f), shape = RoundedCornerShape(28.dp),
            color = Color(0xFF1D1B32), contentColor = Color.White) {
            Column(Modifier.padding(18.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                val review = selected
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Text(if (review == null) "Find a station" else "Review stream",
                        Modifier.weight(1f), style = MaterialTheme.typography.titleLarge)
                    TextButton(onClick = ::back) { Text(if (review == null) "Close" else "Back") }
                }
                if (review != null) {
                    Column(Modifier.weight(1f).verticalScroll(rememberScrollState()),
                        verticalArrangement = Arrangement.spacedBy(14.dp)) {
                        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                            ArtworkBadge(remember(review.station.name) { ArtSlot(Picture.STATION,review.station.name) })
                            Text(review.station.name, style = MaterialTheme.typography.headlineSmall)
                        }
                        Text(listOf(review.provider.label,review.country,review.codec)
                            .filter { it.isNotBlank() }.joinToString(" · "))
                        Text(review.host, color = MaterialTheme.colorScheme.primary)
                        if (review.restriction == null) {
                            SelectionContainer { Text(review.station.stream, style = MaterialTheme.typography.bodySmall) }
                        }
                        Text(review.restriction ?: "The gateway checks the stream at playback. Playing replaces current audio without saving a favorite.")
                        if (!canPlay) Text("Wait for the speaker to be available.")
                    }
                    OutlinedButton({ save(review.station) },Modifier.fillMaxWidth(),
                        enabled = reachable && review.restriction == null) { Text("Save to favorites") }
                    Button({ play(review.station) },Modifier.fillMaxWidth().heightIn(min = 52.dp),
                        enabled = canPlay && reachable && review.restriction == null) { Text("Play on SJ9") }
                } else {
                    val github = provider == Directory.GITHUB
                    LazyColumn(Modifier.weight(1f),verticalArrangement = Arrangement.spacedBy(10.dp)) {
                        item {
                            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                Directory.entries.forEach { option ->
                                    FilterChip(selected = provider == option,
                                        onClick = { provider = option; reset() },
                                        enabled = !loading,label = { Text(option.label) })
                                }
                            }
                            Text(if (github) "Browse a GitHub country playlist. Names are filtered on your gateway."
                                else "Radio Browser receives your search name and optional country.",
                                style = MaterialTheme.typography.bodySmall)
                        }
                        item {
                            OutlinedTextField(name,{ name = it; reset() },Modifier.fillMaxWidth(),
                                label = { Text(if (github) "Station name (optional)" else "Station name") },
                                singleLine = true,enabled = !loading)
                        }
                        item {
                            OutlinedTextField(country,{ country = it; reset() },Modifier.fillMaxWidth(),
                                label = { Text(if (github) "Country code" else "Country code (optional)") },
                                placeholder = { Text("FI, EE, SE…") },singleLine = true,enabled = !loading)
                        }
                        item {
                            query.problem?.let { Text(it,style = MaterialTheme.typography.bodySmall) }
                            Button({
                                if (!loading) {
                                    focus.clearFocus()
                                    loading = true
                                    reset()
                                    scope.launch {
                                        try {
                                            results = withContext(Dispatchers.IO) { api.discover(query) }
                                        } catch (e: CancellationException) {
                                            throw e
                                        } catch (e: Exception) {
                                            error = searchFailure(e)
                                        } finally { loading = false }
                                    }
                                }
                            },Modifier.fillMaxWidth().heightIn(min = 50.dp),
                                enabled = reachable && !loading && query.problem == null) {
                                Text(if (loading) "Searching…" else "Search")
                            }
                            if (!reachable) Text("Gateway offline")
                            error?.let { Text(it,color = MaterialTheme.colorScheme.error) }
                            results?.let { rows ->
                                Text(if (rows.isEmpty()) "No matches. Try a different name or country."
                                    else "Select a stream to review it.")
                            }
                        }
                        items(results.orEmpty()) { row ->
                            Card(onClick = { selected = row }, modifier = Modifier.fillMaxWidth(),
                                colors = CardDefaults.cardColors(containerColor = Color(0xFF343052),
                                    contentColor = Color.White)) {
                                Column(Modifier.padding(16.dp)) {
                                    Text(row.station.name,style = MaterialTheme.typography.titleMedium)
                                    Text(listOf(row.provider.label,row.country,row.codec).filter { it.isNotBlank() }
                                        .joinToString(" · "),color = MaterialTheme.colorScheme.primary)
                                    Text(row.host,style = MaterialTheme.typography.bodySmall)
                                    row.restriction?.let { Text(it,color = MaterialTheme.colorScheme.error) }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
