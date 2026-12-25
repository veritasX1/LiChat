package io.github.veritasx1.lichat

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import io.github.veritasx1.lichat.ui.Bubble
import org.json.JSONObject

/** Debug only (07ecc820): invented bubbles, no account, to measure the ink.
 *  adb shell am start -n <package>/io.github.veritasx1.lichat.InkProbe --ei blasen 8 --ez gross true [--ez tinte false] */
class InkProbe : ComponentActivity() {
    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        val count = intent.getIntExtra("blasen", 3)
        val large = intent.getBooleanExtra("gross", false)
        val ink = intent.getBooleanExtra("tinte", true)
        val text = if (large) "Wir schenken Erika Mustermann die Karten fürs Konzert, aber davon weiß noch niemand etwas. ".repeat(3).trim() else "Ich bringe die Torte mit"
        setContent {
            LazyColumn(Modifier.fillMaxSize().padding(top = 48.dp)) {
                items(count + 30) { n ->
                    val m = JSONObject().put("mid", "probe$n").put("text", if (n < count) text else "Zeile $n")
                    if (ink && n < count) m.put("effekt", "tinte")
                    Bubble(m, n % 2 == 0, Modifier.padding(4.dp))
                }
            }
        }
    }
}
