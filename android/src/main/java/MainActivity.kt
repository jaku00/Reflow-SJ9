package io.github.jaku00.reflow

import android.graphics.BitmapFactory
import android.os.Bundle
import android.util.Base64
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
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
                Reflow(prefs.getString("host","").orEmpty(), prefs.getString("port","8085").orEmpty()) { g ->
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
    var settings by rememberSaveable { mutableStateOf(saved.isBlank()) }
    var tested by rememberSaveable { mutableStateOf(false) }
    var attempt by remember { mutableIntStateOf(0) }
    val changed = host != saved || port != savedPort
    val draft = remember(host,port) { Gateway.parse(host,port) }
    val endpoint = if (!settings) Gateway.parse(saved,savedPort)
        else if (tested || !changed) draft else null
    val owner = LocalLifecycleOwner.current
    var status by remember(endpoint?.host,endpoint?.port,attempt) { mutableStateOf<Status?>(null) }
    LaunchedEffect(endpoint?.host,endpoint?.port,owner,attempt) {
        val target = endpoint ?: return@LaunchedEffect
        owner.lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) {
            status = null
            while (isActive) {
                status = withContext(Dispatchers.IO) { runCatching { target.read() }.getOrDefault(Status()) }
                delay(if (status?.online == true) 3500L else 6000L)
            }
        }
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
        AnimatedContent(settings,Modifier.weight(1f),transitionSpec = {
            (fadeIn(tween(190)) + slideInVertically { it/24 }) togetherWith fadeOut(tween(110))
        },label = "Page") { setup ->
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
                        draft?.let { save(it); saved=host; savedPort=port; tested=false; settings=false }
                    },Modifier.fillMaxWidth().heightIn(min=54.dp),enabled=draft!=null && connected) {
                        Text("Save and open player")
                    }
                } else if (current?.online == true) {
                    Column(Modifier.fillMaxWidth(),horizontalAlignment=Alignment.CenterHorizontally) {
                        Cover(current.art)
                        Spacer(Modifier.height(20.dp))
                        Text(current.state.uppercase(),color=mint,letterSpacing=2.sp,fontSize=12.sp)
                        Text(current.title,color=Color.White,fontWeight=FontWeight.Bold,fontSize=25.sp)
                        if(current.artist.isNotBlank()) Text(current.artist,color=lavender,fontSize=18.sp)
                    }
                    Glass {
                        Text("Source & quality",color=lavender,fontWeight=FontWeight.Bold)
                        current.details.forEach { (k,v) -> Detail(k,v) }
                    }
                }
            }
        }
        Row(Modifier.padding(vertical=10.dp).widthIn(max=420.dp).shadow(12.dp,pill)
            .background(Color(0xFF242338),pill).border(1.dp,Color(0x55CDBDFF),pill).padding(6.dp)) {
            listOf("Player","Connection").forEachIndexed { index,name ->
                val selected = settings == (index==1)
                val tint by animateColorAsState(if(selected) Color(0xFF6950C6) else Color.Transparent,label="Tab")
                TextButton({
                    settings=index==1
                    if (!settings) { host=saved; port=savedPort; tested=false }
                },Modifier.weight(1f).background(tint,pill).heightIn(min=48.dp),
                    enabled=index==1 || saved.isNotEmpty()) { Text(name,color=if(selected) Color.White else soft) }
            }
        }
    }
}
