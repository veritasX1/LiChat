package io.github.veritasx1.lichat.core

import android.media.Image
import android.media.MediaCodec
import android.media.MediaCodecList
import android.media.MediaFormat
import java.nio.ByteBuffer

/*
 * WebM stickers, see-through ones too. The colours are one film and how much shows through is a second one, tucked into the same file beside
 * every picture (BlockAdditional). Android's players show only the first, and a sticker becomes a full rectangle. So both are decoded here, in
 * the background, and put together picture by picture.
 */

/** What is in such a file: [private] is what the decoder needs to know first, [strip] stands in front of every picture without being repeated. */
internal class WebmClip(val data: ByteArray, val codec: String, val wide: Int, val high: Int, val private: ByteArray?, val strip: ByteArray, val bt709: Boolean, val full: Boolean, val frames: List<Frame>) {
    /** [at] in ms; where the colours and how much shows through stand in the file. */
    class Frame(val at: Long, val from: Int, val size: Int, val alphaFrom: Int, val alphaSize: Int)
    val seeThrough = frames.any { it.alphaSize > 0 }
    /** How long all of it takes until it begins again. */
    val lasts = frames.last().at + if (frames.size > 1) (frames.last().at / (frames.size - 1)).coerceIn(1, 1000) else 1000

    companion object {
        const val PIXELS_MAX = 1920L * 1920
        /** What may be shown needs six at most; Stickers.webmClean goes no deeper either. */
        private const val DEPTH_MAX = 12

        /** [data] has been cleaned: every length in it is right. Null when it is none that can be shown. */
        fun of(data: ByteArray): WebmClip? {
            fun number(at: Int, whole: Boolean): Pair<Long, Int> {
                val first = data[at].toInt() and 255; val length = Integer.numberOfLeadingZeros(first) - 23; var value = 0L
                for (i in 0 until length) value = (value shl 8) or (data[at + i].toLong() and 255)
                return (if (whole) value else value and ((1L shl 7 * length) - 1)) to length
            }
            fun value(from: Int, to: Int): Long { var v = 0L; for (i in from until to) v = (v shl 8) or (data[i].toLong() and 255); return v }
            class Track { var number = 0L; var codec = ""; var wide = 0; var high = 0; var private: ByteArray? = null; var strip = ByteArray(0); var bt709: Boolean? = null; var full = false }
            var scale = 1_000_000L; var cluster = 0L; var track: Track? = null; var open = Track(); val frames = mutableListOf<Frame>()
            var from = 0; var size = 0; var time = 0; var number = -1L; var alphaFrom = 0; var alphaSize = 0; var which = 1L; var addFrom = 0; var addSize = 0
            fun block(at: Int, stop: Int) { val (n, used) = number(at, false); number = n; time = value(at + used, at + used + 2).toShort().toInt(); from = at + used + 3; size = stop - from }
            fun add() { if (number == track?.number && size > 0) frames += Frame((cluster + time) * scale / 1_000_000, from, size, alphaFrom, alphaSize) }
            fun walk(start: Int, end: Int, deep: Int = 0) {
                require(deep < DEPTH_MAX)
                var at = start
                while (at < end) {
                    val (name, used) = number(at, true); at += used
                    val (length, more) = number(at, false); at += more
                    val stop = if (length == (1L shl 7 * more) - 1) end else at + length.toInt()
                    when (name) {
                        // the two that may be of unknown length are not looked into but walked through: their parts carry other names than what stands around them
                        0x18538067L -> continue
                        0x1F43B675L -> { cluster = 0; continue }
                        0x1654AE6BL, 0x1549A966L, 0xE0L, 0x55B0L, 0x6D80L, 0x6240L, 0x5034L, 0x75A1L -> walk(at, stop, deep + 1)
                        0xAEL -> { open = Track(); walk(at, stop, deep + 1); if (track == null && open.wide > 0 && open.high > 0) track = open }
                        0xA0L -> { number = -1; size = 0; alphaSize = 0; walk(at, stop, deep + 1); add(); alphaSize = 0 }
                        0xA6L -> { which = 1; addSize = 0; walk(at, stop, deep + 1); if (which == 1L) { alphaFrom = addFrom; alphaSize = addSize } }
                        0xEEL -> which = value(at, stop)
                        0xA5L -> { addFrom = at; addSize = stop - at }
                        0xA1L -> block(at, stop)
                        0xA3L -> { block(at, stop); add() }
                        0xE7L -> cluster = value(at, stop)
                        0x2AD7B1L -> scale = value(at, stop)
                        0xD7L -> open.number = value(at, stop)
                        0x86L -> open.codec = String(data, at, stop - at, Charsets.ISO_8859_1).trimEnd('\u0000')
                        0xB0L -> open.wide = value(at, stop).coerceIn(0, 100_000).toInt()
                        0xBAL -> open.high = value(at, stop).coerceIn(0, 100_000).toInt()
                        0x63A2L -> open.private = data.copyOfRange(at, stop)
                        0x4255L -> open.strip = data.copyOfRange(at, stop)
                        0x55B1L -> open.bt709 = when (value(at, stop)) { 1L -> true; 5L, 6L -> false; else -> open.bt709 }
                        0x55B9L -> open.full = value(at, stop) == 2L
                    }
                    at = stop
                }
            }
            try { walk(0, data.size) } catch (_: IndexOutOfBoundsException) { return null } catch (_: IllegalArgumentException) { return null } catch (_: NegativeArraySizeException) { return null }
            val t = track ?: return null; val kind = mapOf("V_VP8" to "video/x-vnd.on2.vp8", "V_VP9" to "video/x-vnd.on2.vp9", "V_AV1" to "video/av01")[t.codec] ?: return null
            if (frames.isEmpty() || t.wide.toLong() * t.high > PIXELS_MAX || maxOf(t.wide, t.high) > 4096) return null
            val began = frames[0].at; var last = -1L          // from nought, and never backwards
            val told = frames.map { f -> last = maxOf(last + 1, f.at - began); Frame(last, f.from, f.size, f.alphaFrom, f.alphaSize) }
            return WebmClip(data, kind, t.wide, t.high, t.private, t.strip, t.bt709 ?: (t.high >= 720), t.full, told)
        }
    }
}

/** A clip once unpacked: of every picture only the points that differ from the one before, exactly as they were, and a stretch of one colour
 *  only once. Every entry: how many stay, then n points one by one (n > 0) or -n of the one that follows. So a short sticker runs on
 *  without a decoder and without working out a colour – on a phone several of them together cost more than a core (Michelle 28.12.). */
internal class WebmFilm(val wide: Int, val high: Int, val lasts: Long, private val pictures: List<Pair<Long, IntArray>>) {
    val size get() = pictures.size
    /** In memory, in bytes. */
    val weight = pictures.sumOf { it.second.size } * 4
    fun at(index: Int) = pictures[index].first
    /** Turns the picture before [index] into this one; the first needs none before it. */
    fun draw(index: Int, pixels: IntArray) {
        if (index == 0) pixels.fill(0)
        val change = pictures[index].second; var from = 0; var to = 0
        while (from < change.size) {
            to += change[from]; val count = change[from + 1]
            if (count < 0) { pixels.fill(change[from + 2], to, to - count); from += 3; to -= count }
            else { System.arraycopy(change, from + 2, pixels, to, count); from += 2 + count; to += count }
        }
    }

    /** Takes the pictures down as they are shown; more than [most] bytes are not kept. */
    class Recorder(private val wide: Int, private val high: Int, private val lasts: Long, private val most: Int) {
        private val before = IntArray(wide * high); private val change = IntArray(wide * high + 8)
        private val pictures = mutableListOf<Pair<Long, IntArray>>(); private var weight = 0L
        /** false: it is too much, nothing of it is of use any more. */
        fun add(at: Long, pixels: IntArray): Boolean {
            var used = 0; var x = 0; val n = before.size
            while (x < n) {
                val same = x; while (x < n && pixels[x] == before[x]) x++
                if (x == n) break
                val start = x; var alike = 1; while (x + alike < n && pixels[x + alike] == pixels[x]) alike++
                change[used++] = start - same
                if (alike >= 6) { change[used++] = -alike; change[used++] = pixels[x]; x += alike; continue }
                // goes on until four in a row stay or six are alike: so it is never longer than the picture itself
                var end = x + 1; alike = 1; x++
                while (x < n && x - end < 4) { alike = if (pixels[x] == pixels[x - 1]) alike + 1 else 1; if (alike == 6) { end = minOf(end, x - 5); break }; if (pixels[x] != before[x]) end = x + 1; x++ }
                x = end; change[used++] = end - start
                System.arraycopy(pixels, start, change, used, end - start); used += end - start
            }
            weight += used * 4L; if (weight > most) { pictures.clear(); return false }
            pictures += at to change.copyOf(used); System.arraycopy(pixels, 0, before, 0, n); return true
        }
        fun film(): WebmFilm? = if (pictures.size < 2) null else WebmFilm(wide, high, lasts, pictures.toList())
    }
}

/** Plays a clip picture by picture, over and over. For one thread at a time; [close] it. */
internal class WebmPlayer(private val clip: WebmClip, longest: Int) : AutoCloseable {
    private val step = maxOf(1, (maxOf(clip.wide, clip.high) + longest - 1) / longest)
    val wide = maxOf(1, clip.wide / step); val high = maxOf(1, clip.high / step)
    private val colours = Film(false); private val shows = if (clip.seeThrough) try { Film(true) } catch (e: Exception) { colours.close(); throw e } else null
    private val alpha = ByteArray(wide * high); private var alphaAt = -1L

    /** One decoder. The one in software is asked for: there are as many of it as there are stickers. */
    private inner class Film(private val second: Boolean) : AutoCloseable {
        private val format = MediaFormat.createVideoFormat(clip.codec, clip.wide, clip.high).apply {
            setInteger(MediaFormat.KEY_COLOR_FORMAT, android.media.MediaCodecInfo.CodecCapabilities.COLOR_FormatYUV420Flexible)
            clip.private?.takeIf { clip.codec == "video/av01" && !second }?.let { setByteBuffer("csd-0", ByteBuffer.wrap(it)) }
        }
        private val codec: MediaCodec = run {
            val soft = MediaCodecList(MediaCodecList.REGULAR_CODECS).codecInfos.firstOrNull { i -> !i.isEncoder && (i.name.startsWith("c2.android.") || i.name.startsWith("OMX.google.")) && i.supportedTypes.any { it.equals(clip.codec, true) } }
            val made = if (soft != null) MediaCodec.createByCodecName(soft.name) else MediaCodec.createDecoderByType(clip.codec)
            try { made.configure(format, null, null, 0); made.start(); made } catch (e: Exception) { made.release(); throw e }
        }
        private val info = MediaCodec.BufferInfo(); private var next = 0; private var told = false; private var held = -1

        /** The time of the next picture, or null at the end; then [read] may look at it. */
        fun next(): Long? {
            letGo(); val until = System.nanoTime() + 3_000_000_000
            while (System.nanoTime() < until) {
                while (!told) {
                    val free = codec.dequeueInputBuffer(0); if (free < 0) break
                    while (second && next < clip.frames.size && clip.frames[next].alphaSize == 0) next++
                    val frame = clip.frames.getOrNull(next++)
                    if (frame == null) { codec.queueInputBuffer(free, 0, 0, 0, MediaCodec.BUFFER_FLAG_END_OF_STREAM); told = true; break }
                    val into = codec.getInputBuffer(free)!!; into.clear()
                    if (second) into.put(clip.data, frame.alphaFrom, frame.alphaSize) else { into.put(clip.strip); into.put(clip.data, frame.from, frame.size) }
                    codec.queueInputBuffer(free, 0, into.position(), frame.at * 1000, 0)
                }
                val out = codec.dequeueOutputBuffer(info, 10_000)
                if (out < 0) continue
                if (info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0) { codec.releaseOutputBuffer(out, false); return null }
                held = out; return info.presentationTimeUs / 1000
            }
            throw java.io.IOException("Der Decoder antwortet nicht")
        }
        fun <T> read(job: (Image) -> T): T = codec.getOutputImage(held)!!.use(job)
        private fun letGo() { if (held >= 0) { codec.releaseOutputBuffer(held, false); held = -1 } }
        fun again() { held = -1; codec.flush(); next = 0; told = false }
        override fun close() { runCatching { codec.release() } }
    }

    /** The time of the next picture, or null when all have been. With [into] = null it is passed over. */
    fun next(wanted: (Long) -> IntArray?): Long? {
        val at = colours.next() ?: return null
        while (shows != null && alphaAt < at) {
            alphaAt = shows.next() ?: Long.MAX_VALUE
            if (alphaAt != Long.MAX_VALUE) shows.read { image -> val box = image.cropRect; val line = Line(image.planes[0], box.right)
                for (y in 0 until high) { val row = line.at(minOf(box.top + y * step, box.bottom - 1)); val start = y * wide
                    for (x in 0 until wide) alpha[start + x] = row[minOf(box.left + x * step, box.right - 1) * line.apart] } }
        }
        val pixels = wanted(at) ?: return at
        colours.read { image ->
            val box = image.cropRect; val luma = Line(image.planes[0], box.right); val blue = Line(image.planes[1], (box.right + 1) / 2); val red = Line(image.planes[2], (box.right + 1) / 2)
            for (y in 0 until high) { val row = minOf(box.top + y * step, box.bottom - 1)
                points(luma.at(row), luma.apart, blue.at(row / 2), blue.apart, red.at(row / 2), red.apart, if (shows == null) null else alpha, y * wide, pixels, wide, box.left, box.right - 1, step, clip.bt709, clip.full) }
        }
        return at
    }

    /** One line of a plane at a time: asking the buffer for each point takes many times as long. */
    private class Line(plane: Image.Plane, columns: Int) {
        val apart = plane.pixelStride; private val stride = plane.rowStride; private val from = plane.buffer.duplicate()
        private val bytes = ByteArray((columns - 1) * apart + 1); private var last = -1
        fun at(row: Int): ByteArray { if (row != last) { last = row; from.position(row * stride); from.get(bytes) }; return bytes }
    }
    fun again() { colours.again(); shows?.again(); alphaAt = -1 }
    override fun close() { colours.close(); shows?.close() }

    companion object {
        /** One line of a film the way a picture lies in Android's memory: how much shows through is worked in, red comes first. So it is
         *  only copied and nothing is worked out twice – with several stickers on the screen this is what costs the most. */
        fun points(luma: ByteArray, lApart: Int, blue: ByteArray, bApart: Int, red: ByteArray, rApart: Int, alpha: ByteArray?, start: Int, pixels: IntArray, wide: Int, left: Int, last: Int, step: Int, bt709: Boolean, full: Boolean) {
            val rr = if (bt709) 1836 else 1634; val gb = if (bt709) -218 else -401; val gr = if (bt709) -546 else -832; val bb = if (bt709) 2163 else 2066
            var before = -1; var r = 0; var g = 0; var b = 0
            for (x in 0 until wide) {
                val a = if (alpha == null) 255 else alpha[start + x].toInt() and 255
                if (a == 0) { pixels[start + x] = 0; continue }
                val column = minOf(left + x * step, last); val pair = column shr 1
                if (pair != before) {              // two points share their colour
                    before = pair; val cb = (blue[pair * bApart].toInt() and 255) - 128; val cr = (red[pair * rApart].toInt() and 255) - 128
                    r = rr * cr; g = gb * cb + gr * cr; b = bb * cb
                    if (full) { r = r * 224 / 255; g = g * 224 / 255; b = b * 224 / 255 }
                    r += 512; g += 512; b += 512
                }
                val y = luma[column * lApart].toInt() and 255; val l = if (full) y * 1024 else (y - 16) * 1192
                var red8 = (l + r) shr 10; var green8 = (l + g) shr 10; var blue8 = (l + b) shr 10
                if ((red8 or green8 or blue8) and 255.inv() != 0) { red8 = red8.coerceIn(0, 255); green8 = green8.coerceIn(0, 255); blue8 = blue8.coerceIn(0, 255) }
                if (a != 255) { red8 = share(red8 * a); green8 = share(green8 * a); blue8 = share(blue8 * a) }
                pixels[start + x] = (a shl 24) or (blue8 shl 16) or (green8 shl 8) or red8
            }
        }
        /** ÷ 255, rounded */
        private fun share(v: Int) = (v + 128 + ((v + 128) shr 8)) shr 8
    }
}
