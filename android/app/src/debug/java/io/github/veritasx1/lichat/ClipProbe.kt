package io.github.veritasx1.lichat

import android.net.Uri
import android.os.Bundle
import android.util.Log
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.mutableStateOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import io.github.veritasx1.lichat.ui.*
import java.io.File

/** Debug only (7fb41993): makes a clip for a status out of film.mp4 in the app's own outer folder and plays it, no account; with --ez halten true it only shows the first picture.
 *  --ez kamera true: first the camera of the status (4785b820); --es text <words>: these on an area on every picture, clip-text.mp4.
 *  adb push <video> /sdcard/Android/data/<package>/files/film.mp4; adb shell am start -n <package>/io.github.veritasx1.lichat.ClipProbe */
class ClipProbe : ComponentActivity() {
    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        val folder = getExternalFilesDir(null)!!
        val made = mutableStateOf<Clip?>(null)
        val words = intent.getStringExtra("text")
        val camera = mutableStateOf(intent.getBooleanExtra("kamera", false))
        fun work(film: File) = waitWork({
            ClipMaker.prepare(this, Uri.fromFile(film)).let { clip ->
                if (words == null) return@let clip
                val first = ClipMaker.first(clip); val from = System.currentTimeMillis()
                val marks = Drawing(first, film = true, words = 16f).apply { for (g in listOf(Ground.Full, Ground.Half, Ground.None)) { letGo(); take(Font.entries[g.ordinal]); take(g); write(); words(words); begin(androidx.compose.ui.geometry.Offset(first.width / 2f, first.height / 2f), Frame(1f, 0f, 0f), 0f)
                    go(androidx.compose.ui.geometry.Offset(first.width / 2f, first.height * (0.25f + 0.25f * g.ordinal)), Frame(1f, 0f, 0f), 4f); end(androidx.compose.ui.geometry.Offset.Zero, Frame(1f, 0f, 0f), false) } }.overlay()
                File(folder, "marken.png").outputStream().use { marks.compress(android.graphics.Bitmap.CompressFormat.PNG, 100, it) }
                ClipMaker.written(this, clip, marks).also { done ->
                    Log.i("ClipProbe", "Text auf ${first.width}x${first.height} in ${System.currentTimeMillis() - from} ms")
                    // the finished clip against the app's own picture, inside the areas
                    val shown = first.copy(android.graphics.Bitmap.Config.ARGB_8888, true).also { android.graphics.Canvas(it).drawBitmap(marks, 0f, 0f, null) }; val got = ClipMaker.first(done)
                    val apart = IntArray(3); var count = 0
                    for (y in 0 until first.height step 3) for (x in 0 until first.width step 3) if (android.graphics.Color.alpha(marks.getPixel(x, y)) in 40..215) {
                        val a = shown.getPixel(x, y); val b = got.getPixel(x * got.width / first.width, y * got.height / first.height); count++
                        for (c in 0..2) apart[c] += (b shr (16 - 8 * c) and 255) - (a shr (16 - 8 * c) and 255)
                    }
                    Log.i("ClipProbe", "halb durchsichtig: $count Punkte, im Mittel heller als in der App um ${apart.map { it / count.coerceAtLeast(1) }}")
                }
            }
        }) { clip, error ->
            Log.i("ClipProbe", if (clip == null) "Fehler: $error" else "fertig ${clip.data.size} Byte ${clip.seconds} s gekürzt=${clip.cut} Rest=${File(cacheDir, "status-clip").list()?.size}")
            clip?.let { File(folder, if (words == null) "clip.mp4" else "clip-text.mp4").writeBytes(it.data); made.value = it }
        }
        if (!camera.value) work(File(folder, "film.mp4"))
        setContent {
            if (camera.value) {
                StatusCamera(onPhoto = { photo -> camera.value = false; Log.i("ClipProbe", "Foto ${photo.width}x${photo.height}"); File(folder, "foto.jpg").outputStream().use { photo.compress(android.graphics.Bitmap.CompressFormat.JPEG, 90, it) } },
                    onFilm = { raw -> camera.value = false; Log.i("ClipProbe", "Aufnahme ${raw.length()} Byte"); raw.copyTo(File(folder, "film.mp4"), overwrite = true); raw.delete(); work(File(folder, "film.mp4")) }, onClose = { finish() })
                return@setContent
            }
            Box(Modifier.fillMaxSize().background(Color.Black), contentAlignment = Alignment.Center) {
                made.value?.let { clip ->
                    ClipPlayer(clip.data, playing = !intent.getBooleanExtra("halten", false), loop = false, sound = true, onProgress = { if ((it * 20).toInt() % 100 == 0) Log.i("ClipProbe", "läuft $it") },
                        onEnd = { Log.i("ClipProbe", "zu Ende") }, onFailed = { Log.i("ClipProbe", "Wiedergabe gescheitert") })
                }
            }
        }
    }
}
