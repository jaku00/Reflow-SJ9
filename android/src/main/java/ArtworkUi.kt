package io.github.jaku00.reflow

import android.content.Context
import android.graphics.Bitmap
import android.graphics.ImageDecoder
import android.net.Uri
import android.util.AtomicFile
import android.widget.Toast
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts.PickVisualMedia
import androidx.compose.foundation.*
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.*
import androidx.compose.ui.graphics.*
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.*
import java.io.File
import java.nio.ByteBuffer

private fun decode(bytes: ByteArray, edge: Int, embedded: Boolean = false): Bitmap =
    ImageDecoder.decodeBitmap(ImageDecoder.createSource(ByteBuffer.wrap(bytes))) { decoder, info, _ ->
        val allowed = if (embedded) setOf("image/jpeg","image/png")
            else setOf("image/jpeg","image/png","image/webp","image/heif","image/heic","image/avif")
        require(info.mimeType in allowed && !info.isAnimated)
        val (w,h) = artworkSize(info.size.width,info.size.height,edge)
        decoder.setTargetSize(w,h)
        decoder.allocator = ImageDecoder.ALLOCATOR_SOFTWARE
        decoder.setOnPartialImageListener { false }
    }

private fun imageFile(context: Context, id: String): AtomicFile {
    require(id.matches(Regex("[a-f0-9]{64}")))
    return AtomicFile(File(context.noBackupFilesDir,"art-$id.webp"))
}

private fun storeImage(context: Context, id: String, uri: Uri?) {
    val file = imageFile(context,id)
    if (uri == null) {
        file.delete()
        check(!file.baseFile.exists())
        return
    }
    require(uri.scheme == "content")
    val bytes = requireNotNull(context.contentResolver.openInputStream(uri)).use { it.boundedImage(16*1024*1024) }
    val bitmap = decode(bytes,768)
    val out = file.startWrite()
    try {
        check(bitmap.compress(Bitmap.CompressFormat.WEBP_LOSSY,90,out))
        file.finishWrite(out)
    } catch (e: Exception) {
        file.failWrite(out)
        throw e
    } finally { bitmap.recycle() }
}

private class Library(val generation: Int, val edit: (ArtSlot) -> Unit)
internal val LocalGateway = staticCompositionLocalOf<Gateway?> { null }
private val LocalLibrary = staticCompositionLocalOf<Library> { error("Artwork library missing") }

// Keep the picker's target outside the player. The station can change while Photos is open.
@Composable
fun ArtworkLibrary(content: @Composable () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var slot by remember { mutableStateOf<ArtSlot?>(null) }
    var pending by rememberSaveable { mutableStateOf<String?>(null) }
    var generation by remember { mutableIntStateOf(0) }
    var saving by remember { mutableStateOf(false) }
    fun update(id: String, uri: Uri?) {
        saving = true
        scope.launch {
            try {
                withContext(Dispatchers.IO) { storeImage(context,id,uri) }
                generation++
                Toast.makeText(context,if (uri == null) "Picture removed" else "Picture saved on this phone",Toast.LENGTH_SHORT).show()
            } catch (e: CancellationException) {
                throw e
            } catch (_: Exception) {
                Toast.makeText(context,"Could not update picture. Choose a still image up to 16 MB.",Toast.LENGTH_LONG).show()
            } finally { saving = false }
        }
    }
    val picker = rememberLauncherForActivityResult(PickVisualMedia()) { uri ->
        val id = pending
        pending = null
        if (uri != null && id != null) update(id,uri)
    }
    val library = remember(generation) { Library(generation) { if (!saving) slot = it } }
    CompositionLocalProvider(LocalLibrary provides library) { content() }
    slot?.let { target ->
        val exists by produceState(false,target.id) {
            value = withContext(Dispatchers.IO) { imageFile(context,target.id).baseFile.exists() }
        }
        AlertDialog(onDismissRequest = { slot = null },
            title = { Text(target.type.label) },
            text = { Column {
                Text(target.name)
                Text("Choose a picture for this phone only. Reflow saves a resized copy locally.")
                if (exists) TextButton({ slot = null; update(target.id,null) }) { Text("Remove picture") }
            } },
            confirmButton = { Button({
                pending = target.id
                slot = null
                picker.launch(PickVisualMediaRequest(PickVisualMedia.ImageOnly))
            }) { Text(if (exists) "Replace" else "Choose picture") } },
            dismissButton = { TextButton({ slot = null }) { Text("Cancel") } })
    }
}

@Composable
private fun picture(slot: ArtSlot?, data: String = "", edge: Int = 144): ImageBitmap? {
    val context = LocalContext.current
    val generation = LocalLibrary.current.generation
    val gateway = LocalGateway.current
    return key(slot?.id,data,generation,edge,gateway) {
        val bitmap by produceState<ImageBitmap?>(null) {
            value = withContext(Dispatchers.IO) {
                val local = slot?.let { runCatching {
                    val bytes = imageFile(context,it.id).openRead().use { input -> input.boundedImage(4*1024*1024) }
                    decode(bytes,edge)
                }.getOrNull() }
                val embedded = local ?: embeddedImage(data)?.let {
                    runCatching { decode(it,edge,true) }.getOrNull()
                }
                (embedded ?: if (gateway != null && slot != null) {
                    try {
                        gateway.picture(slot)?.let { decode(it,edge,true) }
                    } catch (cancel: kotlinx.coroutines.CancellationException) {
                        throw cancel
                    } catch (_: Exception) { null }
                } else null)?.asImageBitmap()
            }
        }
        bitmap
    }
}

@Composable
fun ArtworkBadge(slot: ArtSlot) {
    val library = LocalLibrary.current
    val art = picture(slot)
    val shape = if (slot.type == Picture.ARTIST) CircleShape else RoundedCornerShape(14.dp)
    Box(Modifier.size(48.dp).clip(shape).background(Color(0xFF504680))
        .border(1.dp,Color(0x66C5B9FF),shape)
        .clickable(onClickLabel="Change ${slot.type.label}") { library.edit(slot) },
        contentAlignment=Alignment.Center) {
        if (art != null) Image(art,slot.type.label,Modifier.fillMaxSize(),contentScale=ContentScale.Crop)
        else Text(slot.name.take(2).uppercase(),color=Color.White)
    }
}

@Composable
fun PlayerArtwork(status: Status) {
    val library = LocalLibrary.current
    val slots = remember(status) { status.artSlots() }
    val cover = slots.firstOrNull { it.type == Picture.ALBUM || it.type == Picture.TRACK }
    val station = slots.firstOrNull { it.type == Picture.STATION }
    val main = cover ?: station
    val art = picture(cover,status.art,768) ?: station?.let { picture(it,edge=768) }
    val shape = RoundedCornerShape(24.dp)
    val frame = Modifier.size(192.dp).rotate(-3f).shadow(16.dp,shape).clip(shape)
        .border(1.dp,Color(0x88C5B9FF),shape)
        .then(if (main == null) Modifier else Modifier.clickable { library.edit(main) })
    if (art == null) Image(painterResource(R.drawable.loop),"Reflow artwork",frame)
    else Image(art,"Now playing artwork",frame,contentScale=ContentScale.Crop)
    if (main != null) TextButton({ library.edit(main) }) { Text("Change ${main.type.label.lowercase()}") }
}
