package io.github.jaku00.reflow

import android.graphics.BitmapFactory
import android.os.Bundle
import android.util.Base64
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.activity.enableEdgeToEdge
import androidx.compose.animation.*
import androidx.compose.animation.core.*
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.*
import androidx.compose.ui.draw.*
import androidx.compose.ui.graphics.*
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.*
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import kotlinx.coroutines.*
import kotlin.math.roundToInt
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics

private val lavender = Color(0xFFC5B9FF)
private val mint = Color(0xFF81ECCE)
private val soft = Color(0xFFCECADF)
private val pill = RoundedCornerShape(32.dp)

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val prefs = getSharedPreferences("gateway", MODE_PRIVATE)
        setContent {
            MaterialTheme(colorScheme = darkColorScheme(primary = lavender)) {
                val permission = android.Manifest.permission.ACCESS_LOCAL_NETWORK
                fun allowed() = checkSelfPermission(permission) == android.content.pm.PackageManager.PERMISSION_GRANTED
                var granted by remember { mutableStateOf(allowed()) }
                val ask = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted = it }
                LifecycleResumeEffect(Unit) {
                    granted = allowed()
                    onPauseOrDispose { }
                }
                if (!granted) {
                    Column(Modifier.fillMaxSize().background(Color(0xFF131129)).safeDrawingPadding()
                        .verticalScroll(rememberScrollState()).padding(24.dp), verticalArrangement = Arrangement.Center) {
                        Glass {
                            Text("Connect to Reflow",fontSize=26.sp,color=Color.White)
                            Text("Allow local network access to reach your gateway and play shared favorites. If prompted only once, you can also enable access in Android app permissions.",color=soft)
                            Button({ ask.launch(permission) }) { Text("Allow local network") }
                            TextButton({ startActivity(android.content.Intent(
                                android.provider.Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                                android.net.Uri.parse("package:$packageName"))) }) { Text("App settings") }
                        }
                    }
                } else Reflow(prefs.getString("host","").orEmpty(), prefs.getString("port","8085").orEmpty()) { g ->
                    prefs.edit().putString("host",g.host).putString("port",g.port.toString()).apply()
                }
            }
        }
    }
}

@Composable
private fun Glass(content: @Composable ColumnScope.() -> Unit) {
    val shape = RoundedCornerShape(26.dp)
    Column(Modifier.fillMaxWidth().shadow(10.dp,shape).background(
        Brush.linearGradient(listOf(Color(0xFF37334F),Color(0xF019192E))),shape)
        .border(1.dp,Brush.linearGradient(listOf(Color(0x777F82BD),Color(0x22FFFFFF))),shape)
        .padding(20.dp), verticalArrangement = Arrangement.spacedBy(14.dp),content = content)
}

@Composable
private fun Detail(name: String, value: String, color: Color = Color.White) {
    Row(Modifier.fillMaxWidth(),horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        Text(name,Modifier.weight(0.42f),color = soft)
        Text(value,Modifier.weight(0.58f),color = color,fontWeight = FontWeight.Medium)
    }
}

@Composable
private fun Cover(data: String) {
    val cover by produceState<ImageBitmap?>(null,data) {
        value = null
        if (data.isNotEmpty()) value = withContext(Dispatchers.Default) {
            runCatching {
                val b = Base64.decode(data.substringAfter(','),Base64.DEFAULT)
                val options = BitmapFactory.Options().apply { inJustDecodeBounds = true }
                BitmapFactory.decodeByteArray(b,0,b.size,options)
                require(options.outWidth in 1..4096 && options.outHeight in 1..4096)
                options.inJustDecodeBounds = false; options.inSampleSize = 1
                while (maxOf(options.outWidth,options.outHeight)/options.inSampleSize > 768)
                    options.inSampleSize *= 2
                BitmapFactory.decodeByteArray(b,0,b.size,options)?.asImageBitmap()
            }.getOrNull()
        }
    }
    val shape = RoundedCornerShape(24.dp)
    val frame = Modifier.size(192.dp).rotate(-3f).shadow(16.dp,shape).clip(shape)
        .border(1.dp,lavender.copy(alpha = .45f),shape)
    Crossfade(cover,label = "Cover") { art ->
        if (art == null) Image(painterResource(R.drawable.loop),"Reflow artwork",frame)
        else Image(art,"Album cover",frame,contentScale = ContentScale.Crop)
    }
}

@Composable
private fun Reflow(initialHost: String, initialPort: String, save: (Gateway) -> Unit) {
    var saved by rememberSaveable { mutableStateOf(initialHost) }
    var savedPort by rememberSaveable { mutableStateOf(initialPort) }
    var host by rememberSaveable { mutableStateOf(saved) }
    var port by rememberSaveable { mutableStateOf(savedPort) }
    var page by rememberSaveable { mutableIntStateOf(if (saved.isBlank()) 2 else 0) }
    val settings = page == 2
    val savedGateway = remember(saved,savedPort) { Gateway.parse(saved,savedPort) }
    var sending by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    var adjusting by remember { mutableStateOf(false) }
    var feedback by remember(savedGateway) { mutableStateOf("") }
    var revision by remember { mutableIntStateOf(0) }
    var tested by rememberSaveable { mutableStateOf(false) }
    var attempt by remember { mutableIntStateOf(0) }
    val changed = host != saved || port != savedPort
    val draft = remember(host,port) { Gateway.parse(host,port) }
    val endpoint = if (!settings) savedGateway
        else if (tested || !changed) draft else null
    val owner = LocalLifecycleOwner.current
    var status by remember(endpoint?.host,endpoint?.port,attempt) { mutableStateOf<Status?>(null) }
    LaunchedEffect(endpoint?.host,endpoint?.port,owner,attempt,revision) {
        val target = endpoint ?: return@LaunchedEffect
        val started = revision
        if (adjusting) return@LaunchedEffect
        owner.lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) {
            try {
                while (isActive && revision == started) {
                    val next = withContext(Dispatchers.IO) { runCatching { target.read() }.getOrDefault(Status()) }
                    if (revision != started) break
                    status = next
                    delay(if (next.online == true) 1500L else 5000L)
                }
            } finally {
                if (revision == started) status = null
            }
        }
    }
    LaunchedEffect(feedback) {
        if (feedback.isNotBlank()) { delay(6000); feedback = "" }
    }
    val current = status
    val connected = !current?.version.isNullOrEmpty()
    val gateway = when {
        endpoint == null -> "Not tested"
        current == null -> "Checking…"
        connected -> "Online · v${current.version}"
        else -> "Unreachable"
    }
    val speaker = when(current?.online) { true -> "Online"; false -> "Offline"; null -> "Unknown" }
    Column(Modifier.fillMaxSize().background(Brush.verticalGradient(listOf(
        Color(0xFF292344),Color(0xFF101127),Color(0xFF090A15))))
        .safeDrawingPadding().imePadding().padding(horizontal = 20.dp),
        horizontalAlignment = Alignment.CenterHorizontally) {
        Row(Modifier.fillMaxWidth().padding(vertical = 14.dp),horizontalArrangement = Arrangement.SpaceBetween) {
            Text("∞  Reflow",color = Color.White,fontWeight = FontWeight.Bold,fontSize = 22.sp)
            Text("●  SJ9 · $speaker",color = if(current?.online == true) mint else soft)
        }
        AnimatedContent(page,Modifier.weight(1f),transitionSpec = {
            (fadeIn(tween(190)) + slideInVertically { it/24 }) togetherWith fadeOut(tween(110))
        },label = "Page") { screen ->
            if (screen == 1 && savedGateway != null) {
                RadioScreen(savedGateway,current,sending || adjusting) {
                    sending = it
                    if (!it) revision++
                }
                return@AnimatedContent
            }
            val setup = screen == 2
            Column(Modifier.fillMaxSize().widthIn(max = 540.dp).verticalScroll(rememberScrollState())
                .padding(vertical = 14.dp),verticalArrangement = Arrangement.spacedBy(20.dp)) {
                Text(if(setup) "Connection" else "Now playing",color = Color.White,
                    fontSize = 32.sp,fontWeight = FontWeight.Bold)
                if (setup) {
                    Glass {
                        OutlinedTextField(host,{ host=it.trim().take(32); tested=false },
                            Modifier.fillMaxWidth(),label={ Text("Gateway IPv4 address") },
                            singleLine=true,shape=RoundedCornerShape(16.dp),keyboardOptions=KeyboardOptions(keyboardType=KeyboardType.Uri))
                        OutlinedTextField(port,{ port=it; tested=false },Modifier.fillMaxWidth(),
                            label={ Text("Port") },singleLine=true,shape=RoundedCornerShape(16.dp),
                            keyboardOptions=KeyboardOptions(keyboardType=KeyboardType.Number))
                        Text(if (draft == null && host.isNotEmpty()) "Enter a private IPv4 address and port 1–65535."
                            else "Use the Reflow gateway on your trusted Wi-Fi.",color = soft)
                        Button({ tested=true; attempt++ },Modifier.fillMaxWidth().heightIn(min=52.dp),
                            enabled=draft != null) { Text("Test connection") }
                    }
                }
                if (setup || current?.online != true) Glass {
                    Detail("Gateway",gateway,if(connected) mint else soft)
                    Detail("LG SJ9",speaker,if(current?.online == true) mint else soft)
                    if(endpoint != null && current != null && current.online != true)
                        Text("Retrying automatically. Check Wi-Fi, gateway access and speaker power.",color=soft)
                }
                if(setup) {
                    Button({
                        draft?.let { save(it); saved=host; savedPort=port; tested=false; page=0 }
                    },Modifier.fillMaxWidth().heightIn(min=54.dp),enabled=draft!=null && connected) {
                        Text("Save and open player")
                    }
                } else if (current?.online == true) {
                    Column(Modifier.fillMaxWidth(),horizontalAlignment=Alignment.CenterHorizontally) {
                        Cover(current.art)
                        Spacer(Modifier.height(20.dp))
                        Text(current.playbackLabel.uppercase(),color=mint,letterSpacing=1.sp,fontSize=12.sp)
                        current.details["Station"]?.takeIf { it != current.title }?.let {
                            Text(it,color=lavender,fontSize=16.sp)
                        }
                        Text(current.title,color=Color.White,fontWeight=FontWeight.Bold,fontSize=25.sp)
                        if(current.artist.isNotBlank()) Text(current.artist,color=lavender,fontSize=18.sp)
                        if (current.spotify != null) {
                            val album = listOfNotNull(current.details["Album"],current.details["Duration"])
                            if (album.isNotEmpty()) Text(album.joinToString(" · "),color=soft)
                        }
                    }
                    if (screen == page && savedGateway != null && current.spotify != null)
                        Glass { SpotifyPanel(savedGateway.spotify,current.spotify) }
                    Glass {
                        Text("Source & quality",color=lavender,fontWeight=FontWeight.Bold)
                        current.details.forEach { (k,v) -> Detail(k,v) }
                    }
                    if (screen == page && savedGateway != null && current.spotify == null)
                        Glass { SpotifyPanel(savedGateway.spotify,null) }
                }
            }
        }
        if (!settings && current?.online == true && savedGateway != null) {
            SoundBar(current, sending || adjusting, if (adjusting) "Checking speaker…" else feedback) { change ->
                if (!sending && !adjusting && status == current) {
                    adjusting = true
                    revision++
                    feedback = ""
                    scope.launch {
                        try {
                            val outcome = withContext(Dispatchers.IO) {
                                try { savedGateway.sound.apply(current,change) }
                                catch (e: CancellationException) { throw e }
                                catch (_: Exception) { Outcome.FAILED }
                            }
                            feedback = outcome.message
                            val fresh = withContext(Dispatchers.IO) {
                                runCatching { savedGateway.read() }.getOrDefault(Status())
                            }
                            status = fresh.takeIf { owner.lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED) }
                        } finally {
                            adjusting = false
                            revision++
                        }
                    }
                }
            }
        }
        Row(Modifier.padding(vertical=10.dp).widthIn(max=420.dp).shadow(12.dp,pill)
            .background(Color(0xFF242338),pill).border(1.dp,Color(0x55CDBDFF),pill).padding(6.dp)) {
            listOf("Player","Radio","Settings").forEachIndexed { index,name ->
                val selected = page == index
                val tint by animateColorAsState(if(selected) Color(0xFF6950C6) else Color.Transparent,label="Tab")
                TextButton({
                    page=index
                    if (index != 2) { host=saved; port=savedPort; tested=false }
                },Modifier.weight(1f).background(tint,pill).heightIn(min=48.dp),
                    enabled=!adjusting && !sending && (index==2 || saved.isNotEmpty())) { Text(name,color=if(selected) Color.White else soft) }
            }
        }
    }
}

@Composable
private fun RadioScreen(gateway: Gateway, status: Status?, sending: Boolean, busy: (Boolean) -> Unit) {
    val scope = rememberCoroutineScope()
    val owner = LocalLifecycleOwner.current
    val online = status?.online == true && status.speakerId.isNotBlank()
    val reachable = !status?.version.isNullOrEmpty()
    var stations by remember(gateway) { mutableStateOf<List<Favorite>?>(null) }
    var failed by remember { mutableStateOf(false) }
    var refresh by remember { mutableIntStateOf(0) }
    var notice by remember { mutableStateOf("") }
    var discovering by remember { mutableStateOf(false) }
    var editing by remember(gateway) { mutableStateOf<Favorite?>(null) }

    LaunchedEffect(gateway,refresh,owner,reachable) {
        failed = false
        if (!reachable) {
            stations = null
            return@LaunchedEffect
        }
        val generation = refresh
        owner.lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) {
            while (isActive) {
                val result = withContext(Dispatchers.IO) { runCatching { gateway.radio.favorites() } }
                if (generation != refresh) break
                stations = result.getOrNull()
                failed = result.isFailure
                delay(12000)
            }
        }
    }

    fun send(station: Favorite?) {
        if (sending || !online) return
        busy(true)
        val label = station?.name ?: "Stop"
        notice = "Sending · $label"
        scope.launch {
            try {
                val result = withContext(Dispatchers.IO) {
                    runCatching { gateway.radio.send(status.speakerId,station) }
                }
                notice = result.exceptionOrNull()?.let { playbackFailure(it) } ?: "Gateway accepted · $label"
            } finally { busy(false) }
        }
    }

    if (discovering) DiscoveryDialog(gateway.radio, reachable, online && !sending,
        close = { discovering = false },
        save = { station -> discovering = false; editing = station },
        play = { station -> discovering = false; send(station) })

    editing?.let { original ->
        FavoriteEditor(original,gateway.radio,stations,reachable,
            close = { editing = null }, refresh = { refresh++ },
            done = { rows, message ->
                refresh++
                stations = rows
                notice = message
                editing = null
            })
    }

    androidx.compose.foundation.lazy.LazyColumn(Modifier.fillMaxSize(),
        verticalArrangement=Arrangement.spacedBy(12.dp),contentPadding=PaddingValues(vertical=12.dp)) {
        item {
            Row(Modifier.fillMaxWidth(),verticalAlignment=Alignment.CenterVertically) {
                Text("Radio",Modifier.weight(1f),fontSize=32.sp,fontWeight=FontWeight.Bold,color=Color.White)
                FilledTonalButton({ discovering = true },enabled=reachable && !sending) { Text("Find a station") }
                TextButton({ refresh++ },enabled=reachable && !sending) { Text("Refresh") }
            }
        }
        stickyHeader {
            Glass {
                Text(when {
                    status == null -> "Checking gateway…"
                    !reachable -> "Gateway unavailable · retrying"
                    !online -> "Speaker unavailable"
                    else -> listOf(status.playbackLabel,status.details["Station"] ?: status.title)
                        .filter { it.isNotBlank() }.joinToString(" · ")
                },color=if(online) mint else soft,maxLines=2,overflow=androidx.compose.ui.text.style.TextOverflow.Ellipsis)
                if (notice.isNotBlank()) Text(notice,color=soft,maxLines=2,overflow=androidx.compose.ui.text.style.TextOverflow.Ellipsis)
                Button({ send(null) },Modifier.fillMaxWidth().heightIn(min=50.dp),
                    enabled=online && !sending && status?.spotify == null) {
                    Text("■   Stop")
                }
            }
        }
        item {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Text("Shared favorites",Modifier.weight(1f),fontSize=21.sp,fontWeight=FontWeight.Bold,color=Color.White)
                TextButton({ editing = Favorite("","") },enabled=reachable && !sending) { Text("+ Add") }
            }
            val message = when {
                !reachable -> "Connect to the gateway to load favorites."
                failed -> "Could not load favorites. Retrying automatically."
                stations == null -> "Loading favorites…"
                stations.isNullOrEmpty() -> "No favorites yet. Find a station or add a stream URL."
                else -> ""
            }
            if (message.isNotBlank()) Text(message,color=soft,modifier=Modifier.padding(top=10.dp))
        }
        val rows = stations.orEmpty()
        items(rows.size, key = { rows[it].key!!.id }) { i ->
            val station = rows[i]
            val active = status?.details?.get("Station") == station.name
            val shape = RoundedCornerShape(22.dp)
            Row(Modifier.fillMaxWidth().clip(shape).background(Brush.horizontalGradient(
                listOf(if(active) Color(0xFF524690) else Color(0xFF312D4B),Color(0xFF1E1C34))))
                .border(1.dp,if(active) lavender else Color(0x40CABEFF),shape)
                .padding(end=6.dp),verticalAlignment=Alignment.CenterVertically) {
                Row(Modifier.weight(1f).clickable(enabled=online && !sending,onClickLabel="Play station") { send(station) }
                    .padding(14.dp),verticalAlignment=Alignment.CenterVertically) {
                    Text(station.name,Modifier.weight(1f),color=if(online) Color.White else soft,
                        fontWeight=FontWeight.SemiBold,fontSize=18.sp)
                    Text("▶",Modifier.background(Color(0x336F5EEA),pill).padding(10.dp),color=lavender)
                }
                TextButton({ editing = station },enabled=reachable && !sending) { Text("Edit") }
            }
        }
    }
}

@Composable
private fun SoundBar(s: Status, busy: Boolean, notice: String, send: (Adjustment) -> Unit) {
    val level = s.volume
    val muted = s.muted
    if (level == null || muted == null || !validSpeakerId(s.speakerId)) {
        Text("Volume unavailable", color = soft)
        return
    }
    var preview by remember(s.speakerId, level, muted, busy) { mutableStateOf<Int?>(null) }
    val shape = RoundedCornerShape(24.dp)
    Column(Modifier.widthIn(max = 540.dp).fillMaxWidth().background(
        Brush.horizontalGradient(listOf(Color(0xFF322D51),Color(0xFF1D1B30))),shape)
        .border(1.dp,Color(0x55CDBDFF),shape).padding(horizontal = 12.dp, vertical = 4.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("Vol $level", color = Color.White, fontWeight = FontWeight.Bold)
            Slider(value = (preview ?: level).toFloat(),
                onValueChange = { preview = it.roundToInt().coerceIn(0,100) },
                valueRange = 0f..100f, enabled = !busy,
                modifier = Modifier.weight(1f).padding(horizontal = 8.dp)
                    .semantics { contentDescription = "Preview volume" })
            FilledTonalButton(onClick = { send(Adjustment.Mute(!muted)) }, enabled = !busy,
                contentPadding = PaddingValues(horizontal = 12.dp)) {
                Text(if (muted) "Unmute" else "Mute")
            }
        }
        preview?.takeIf { it != level }?.let { target ->
            Row(Modifier.fillMaxWidth(),horizontalArrangement = Arrangement.End) {
                TextButton({ preview = null }) { Text("Cancel") }
                Button({ send(Adjustment.Volume(target)) }, enabled = !busy) {
                    Text("Apply $target")
                }
            }
        }
        if (notice.isNotBlank()) Text(notice, color = soft, fontSize = 14.sp)
    }
}
