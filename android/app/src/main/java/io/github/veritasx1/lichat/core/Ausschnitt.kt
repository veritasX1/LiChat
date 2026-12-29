package io.github.veritasx1.lichat.core

import kotlin.math.floor

/** Which part of a photo becomes a profile picture (afaa478e), like „Bewegen und skalieren“ on an iPhone. The photo always fills the circle.
 *  [x] and [y]: the middle as a share of the upright photo; [zoom]: how much larger than „just fills the circle“. The twin of ausschnitt.py; both are
 *  checked against shared/ausschnitt/faelle.json. */
data class Crop(val x: Double = 0.5, val y: Double = 0.5, val zoom: Double = 1.0) {
    /** How much of the photo is across the circle, in its own dots. */
    fun side(wide: Int, high: Int) = minOf(wide, high) / zoom

    fun inside(wide: Int, high: Int): Crop {
        val large = zoom.coerceIn(1.0, ZOOM_MAX); val half = minOf(wide, high) / large / 2
        fun kept(middle: Double, size: Int) = minOf(maxOf(middle, half / size), 1 - half / size)
        return Crop(kept(x, wide), kept(y, high), large)
    }

    /** The photo is pulled, in circles (1 = as far as the circle is wide). */
    fun moved(wide: Int, high: Int, across: Double, down: Double) = side(wide, high).let { copy(x = x - across * it / wide, y = y - down * it / high).inside(wide, high) }

    /** What is under the fingers stays there; it is that far from the middle, in circles. */
    fun larger(wide: Int, high: Int, by: Double, across: Double = 0.0, down: Double = 0.0): Crop {
        val large = (zoom * by).coerceIn(1.0, ZOOM_MAX); val less = side(wide, high) - minOf(wide, high) / large
        return Crop(x + across * less / wide, y + down * less / high, large).inside(wide, high)
    }

    /** Left, top and side in whole dots of the upright photo. */
    fun square(wide: Int, high: Int): Triple<Int, Int, Int> {
        val kept = inside(wide, high); val side = floor(kept.side(wide, high) + 1e-6).toInt().coerceAtLeast(1)
        fun from(middle: Double, size: Int) = floor(middle * size - side / 2.0 + 1e-6).toInt().coerceIn(0, size - side)
        return Triple(from(kept.x, wide), from(kept.y, high), side)
    }

    companion object { const val ZOOM_MAX = 5.0 }
}
