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
import io.github.veritasx1.lichat.ui.ClipPlayer
import java.io.File

/** Debug only (7fb41993): makes a clip for a status out of film.mp4 in the app's own outer folder and plays it, no account; with --ez halten true it only shows the first picture.
 *  adb push <video> /sdcard/Android/data/<package>/files/film.mp4; adb shell am start -n <package>/io.github.veritasx1.lichat.ClipProbe */
class ClipProbe : ComponentActivity() {
    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        val folder = getExternalFilesDir(null)!!
        val made = mutableStateOf<Clip?>(null)
        waitWork({ ClipMaker.prepare(this, Uri.fromFile(File(folder, "film.mp4"))) }) { clip, error ->
            Log.i("ClipProbe", if (clip == null) "Fehler: $error" else "fertig ${clip.data.size} Byte ${clip.seconds} s gekürzt=${clip.cut} Rest=${File(cacheDir, "status-clip").list()?.size}")
            clip?.let { File(folder, "clip.mp4").writeBytes(it.data); made.value = it }
        }
        setContent {
            Box(Modifier.fillMaxSize().background(Color.Black), contentAlignment = Alignment.Center) {
                made.value?.let { clip ->
                    ClipPlayer(clip.data, playing = !intent.getBooleanExtra("halten", false), loop = false, sound = true, onProgress = { if ((it * 20).toInt() % 100 == 0) Log.i("ClipProbe", "läuft $it") },
                        onEnd = { Log.i("ClipProbe", "zu Ende") }, onFailed = { Log.i("ClipProbe", "Wiedergabe gescheitert") })
                }
            }
        }
    }
}
