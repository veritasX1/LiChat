package io.github.veritasx1.lichat

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import io.github.veritasx1.lichat.core.Sticker
import io.github.veritasx1.lichat.ui.StickerView

/** Debug only (b48db666): the files in files/proben (put there with run-as) as stickers on a coloured ground, no account needed.
 *  adb shell am start -n <package>/io.github.veritasx1.lichat.StickerProbe [--ez still true] */
class StickerProbe : ComponentActivity() {
    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        val files = java.io.File(filesDir, "proben").listFiles().orEmpty().sortedBy { it.name }.map { it.name to it.readBytes() }; val move = !intent.getBooleanExtra("still", false)
        setContent {
            LazyVerticalGrid(GridCells.Fixed(3), Modifier.fillMaxSize().background(Color(0xFFFFE08A)).padding(top = 48.dp)) {
                items(files.size) { n -> StickerView(files[n].second, Sticker.sniff(files[n].second) ?: "video/webm", files[n].first, Modifier.padding(6.dp).size(120.dp), animate = move) }
            }
        }
    }
}
