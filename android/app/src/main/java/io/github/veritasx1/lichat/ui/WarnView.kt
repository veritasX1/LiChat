package io.github.veritasx1.lichat.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp

const val WARNS = "Hier wartet LiChat auf deine Entscheidung"

/** In the list, as long as LiChat has stopped sending there and nobody has decided (e1a70e45). */
@Composable
internal fun WarnSign(modifier: Modifier = Modifier, size: Dp = 16.dp) {
    val red = palette().red
    Canvas(modifier.size(size).semantics { contentDescription = WARNS }) {
        val w = this.size.width; val edge = w * 0.12f
        val triangle = Path().apply { moveTo(w / 2, w * 0.12f); lineTo(w - edge, w * 0.86f); lineTo(edge, w * 0.86f); close() }
        drawPath(triangle, red); drawPath(triangle, red, style = Stroke(edge, join = StrokeJoin.Round))
        drawRoundRect(Color.White, Offset(w * 0.45f, w * 0.34f), Size(w * 0.1f, w * 0.27f), CornerRadius(w * 0.05f))
        drawCircle(Color.White, w * 0.06f, Offset(w / 2, w * 0.74f))
    }
}
