package io.github.veritasx1.lichat.core

import java.io.ByteArrayOutputStream
import java.io.File
import java.io.OutputStream
import java.io.RandomAccessFile
import java.nio.ByteBuffer
import java.nio.channels.FileChannel

/** A recording in its own format, with nothing but its sound (7a56fb6b): MP3, Ogg (Vorbis, Opus), WAV and FLAC. No title, no cover, no place, no device,
 *  no time – and nothing loses quality. Copied is only what is known to be sound; whatever stands before, between and behind is left out. What does not
 *  fit is not guessed at: [Unclear], then the person is asked. The same as linux/lichat/tonspur.py, tried on shared/aufnahmen; only FLAC goes another
 *  way: frame by frame here, written anew there. */
object Tonspur {
    /** It cannot be told for sure what in it is sound. */
    class Unclear(why: String) : Exception(why)

    class Made(val ending: String, val mime: String)

    /** Writes the sound of [source] into [target]. null: none of these formats. */
    fun clean(source: File, target: File): Made? = RandomAccessFile(source, "r").use { file ->
        val size = file.length()
        if (size < 16) return null
        if (size > Int.MAX_VALUE) throw Unclear("zu groß")
        val data = Data(file.channel.map(FileChannel.MapMode.READ_ONLY, 0, size))
        val start = afterId3(data, 0)
        target.outputStream().buffered(1 shl 16).use { out ->
            when {
                data.has(start, "fLaC") -> { flac(data, start, out); Made("flac", "audio/flac") }
                data.has(start, "RIFF") && data.has(start + 8, "WAVE") -> { wave(data, start, out); Made("wav", "audio/x-wav") }
                data.has(start, "OggS") -> Made(if (ogg(data, start, out)) "opus" else "ogg", "audio/ogg")
                else -> if (mp3(data, start, out)) Made("mp3", "audio/mpeg") else null
            }
        }
    }

    private class Data(private val all: ByteBuffer) {
        val size = all.limit()
        /** Behind the end: 0. */
        operator fun get(at: Int): Int = if (at < size) all.get(at).toInt() and 255 else 0
        fun has(at: Int, what: String) = at >= 0 && at + what.length <= size && what.indices.all { this[at + it] == what[it].code }
        fun bytes(from: Int, to: Int) = ByteArray(to - from).also { val b = all.duplicate(); b.position(from); b.get(it) }
        fun copy(from: Int, length: Int, out: OutputStream) {
            var at = from
            while (at < from + length) { val end = minOf(at.toLong() + (1 shl 20), (from + length).toLong()).toInt(); out.write(bytes(at, end)); at = end }
        }
        fun find(what: Int, from: Int): Int { for (i in from until size) if (this[i] == what) return i; return size }
        fun find(what: String, from: Int): Int { var i = from; while (i + what.length <= size) { if (this[i] == what[0].code && has(i, what)) return i; i++ }; return -1 }
        fun little(at: Int, count: Int = 4): Long = (0 until count).sumOf { this[at + it].toLong() shl 8 * it }
    }

    private fun ByteArray.has(at: Int, what: String) = at >= 0 && at + what.length <= size && what.indices.all { this[at + it] == what[it].code.toByte() }
    private fun ByteArray.u(at: Int) = this[at].toInt() and 255
    private fun little(value: Long, count: Int = 4) = ByteArray(count) { (value shr 8 * it).toByte() }
    private fun ascii(text: String) = text.toByteArray(Charsets.ISO_8859_1)

    private fun afterId3(data: Data, from: Int): Int {
        var at = from
        while (data.has(at, "ID3") && at + 10 <= data.size && (6..9).all { data[at + it] < 128 }) {
            val end = at.toLong() + 10 + (data[at + 6] shl 21 or (data[at + 7] shl 14) or (data[at + 8] shl 7) or data[at + 9]) + if (data[at + 5] and 16 != 0) 10 else 0
            if (end > data.size) break
            at = end.toInt()
        }
        return at
    }

    // MP3 ------------------------------------------------------------------------------------------

    private val RATES = intArrayOf(44100, 48000, 32000)
    private val FIRST = intArrayOf(0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320)
    private val SECOND = intArrayOf(0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160)

    /** [kind]: what stays the same in all of them; [side]: where the side information ends. */
    private class Frame(val length: Int, val kind: Int, val side: Int)

    /** The Layer III frame at [at]; null: there is none. */
    private fun frame(data: Data, at: Int): Frame? {
        if (at + 4 > data.size) return null
        val b = data[at + 1]; val c = data[at + 2]; val d = data[at + 3]
        val version = b shr 3 and 3                                     // 3: MPEG 1, 2: MPEG 2, 0: 2.5
        if (data[at] != 0xFF || b and 0xE6 != 0xE2 || version == 1 || c shr 4 !in 1..14 || c shr 2 and 3 == 3 || d and 3 == 2) return null
        val rate = RATES[c shr 2 and 3] shr when (version) { 3 -> 0; 2 -> 1; else -> 2 }
        val first = version == 3
        val length = (if (first) 144 else 72) * (if (first) FIRST else SECOND)[c shr 4] * 1000 / rate + (c shr 1 and 1)
        val mono = d shr 6 == 3
        return Frame(length, version * 100_000 + rate, 4 + if (first) (if (mono) 17 else 32) else (if (mono) 9 else 17))
    }

    /** Frame by frame. A frame counts when another one of its kind, or the end, or a tag follows it. */
    private fun mp3(data: Data, start: Int, out: OutputStream): Boolean {
        var at = start; var same: Int? = null; var number = 0; var told = false
        while (at < data.size) {
            val found = frame(data, at)
            if (found != null && (same == null || found.kind == same) && at.toLong() + found.length <= data.size) {
                val following = at + found.length
                if (following == data.size || TAGS.any { data.has(following, it) } || frame(data, following)?.kind == found.kind || number > 1 && same == found.kind) {
                    val one = data.bytes(at, following); same = found.kind
                    val note = info(one, found.side)
                    if (note == null) { out.write(one); number++ }
                    else if (number == 0 && !told) { out.write(note); told = true }          // how long it is, for the first only: joined files have one each
                    at = following
                    continue
                }
            }
            val tag = afterId3(data, at)
            at = if (tag > at) tag else data.find(0xFF, at + 1)
        }
        return number > 1
    }
    private val TAGS = listOf("ID3", "TAG", "APETAGEX", "LYRICSBE")

    /** The silent first frame that says how long it is and what a player leaves out at both ends: those numbers, nothing behind them. null: a frame with sound. */
    private fun info(one: ByteArray, side: Int): ByteArray? {
        val end: Int
        if (one.has(36, "VBRI")) {
            if (one.size < 60) throw Unclear("abgeschnitten")
            end = 62 + (one.u(54) shl 8 or one.u(55)) * (one.u(58) shl 8 or one.u(59))
        } else if (one.has(side, "Xing") || one.has(side, "Info")) {
            if (one.size < side + 8) throw Unclear("abgeschnitten")
            val flags = one.u(side + 7)
            end = side + 8 + (if (flags and 1 != 0) 4 else 0) + (if (flags and 2 != 0) 4 else 0) + (if (flags and 4 != 0) 100 else 0) + (if (flags and 8 != 0) 4 else 0)
            if (end + 36 <= one.size && listOf("LAME", "Lavf", "Lavc").any { one.has(end, it) }) {
                // the program's name goes, but only these make a player look at the numbers behind it
                val kept = ByteArray(one.size)
                one.copyInto(kept, 0, 0, end); ascii("LAME").copyInto(kept, end); one.copyInto(kept, end + 9, end + 9, end + 36)
                return kept
            }
        } else return null
        return ByteArray(one.size).also { one.copyInto(it, 0, 0, minOf(end, one.size)) }
    }

    // WAV ------------------------------------------------------------------------------------------

    private val WAVE_REST = byteArrayOf(0, 0, 0, 0, 0x10, 0, 0x80.toByte(), 0, 0, 0xAA.toByte(), 0, 0x38, 0x9B.toByte(), 0x71)          // how the kind of an „extensible“ WAV goes on

    private fun wave(data: Data, start: Int, out: OutputStream) {
        var at = start + 12L; var form: ByteArray? = null; var sound = -1; var size = 0L
        while (at + 8 <= data.size && sound < 0) {
            val here = at.toInt(); val length = data.little(here + 4)
            val isForm = data.has(here, "fmt "); val isSound = data.has(here, "data")
            if ((isForm || isSound) && at + 8 + length > data.size) throw Unclear("abgeschnitten")
            if (isForm && form == null) form = data.bytes(here + 8, here + 8 + minOf(length, 64L).toInt())
            else if (isSound) { sound = here + 8; size = length }
            at += 8 + length + length % 2
        }
        if (form == null || form.size < 16 || sound < 0 || size == 0L) throw Unclear("kein Ton")
        fun short(n: Int) = form.u(n) or (form.u(n + 1) shl 8)
        val channels = short(2); val block = short(12); val bits = short(14)
        val wide = short(0) == 0xFFFE && form.size >= 40 && form.copyOfRange(26, 40).contentEquals(WAVE_REST)
        if ((if (wide) short(24) else short(0)) !in setOf(1, 3, 6, 7) || channels == 0 || block != channels * ((bits + 7) / 8) || block == 0) throw Unclear("unbekannte Art")          // whole samples, float, A-law, µ-law
        val kept = form.copyOf(16) + if (wide) little(22, 2) + form.copyOfRange(18, 40) else ByteArray(0)
        size -= size % block
        out.write(ascii("RIFF") + little(4 + 8 + kept.size + 8 + size + size % 2) + ascii("WAVEfmt ") + little(kept.size.toLong()) + kept + ascii("data") + little(size))
        data.copy(sound, size.toInt(), out)
        out.write(ByteArray((size % 2).toInt()))
    }

    // Ogg ------------------------------------------------------------------------------------------

    private val CRC32 = IntArray(256) { n -> var c = n shl 24; repeat(8) { c = if (c < 0) c shl 1 xor 0x04C11DB7 else c shl 1 }; c }

    /** Ogg's own sum over the page, its place in it counting as nothing. */
    private fun checksum(page: ByteArray): Int {
        var c = 0
        for (i in page.indices) c = c shl 8 xor CRC32[(c ushr 24) xor if (i in 22..25) 0 else page.u(i)]
        return c
    }

    private fun page(flags: Int, position: ByteArray, serial: Long, number: Int, laces: ByteArray, body: ByteArray): ByteArray {
        val page = ascii("OggS\u0000") + flags.toByte() + position + little(serial) + little(number.toLong()) + ByteArray(4) + laces.size.toByte() + laces + body
        return little(checksum(page).toLong()).copyInto(page, 22)
    }

    private class Kept(val wanted: Int) { val packets = mutableListOf(ByteArrayOutputStream()) }

    /** One stream after the other (joined files have several), each: its head, an empty note in place of the one with title and cover, its sound. true: Opus. */
    private fun ogg(data: Data, start: Int, out: OutputStream): Boolean {
        var serial = 0L; var stream = 0L; var number = 0; var opus: Boolean? = null; var held: Kept? = null; var ended = true
        var at = data.find("OggS", start)
        while (at >= 0) {
            // what stands between the pages is left out, but a broken one is not
            if (at + 27 > data.size || data[at + 4] != 0 || at + 27 + data[at + 26] > data.size) throw Unclear("abgeschnitten")
            val from = at + 27 + data[at + 26]
            val end = from + (at + 27 until from).sumOf { data[it] }
            if (end > data.size) throw Unclear("abgeschnitten")
            val whole = data.bytes(at, end)
            if (checksum(whole).toLong() and 0xFFFFFFFF != data.little(at + 22)) throw Unclear("beschädigt")
            val flags = whole.u(5); val position = whole.copyOfRange(6, 14); val mark = data.little(at + 14)
            val laces = whole.copyOfRange(27, from - at); val body = whole.copyOfRange(from - at, whole.size)
            at = data.find("OggS", end)
            if (flags and 2 != 0) {
                if (!ended || held != null) throw Unclear("mehrere Spuren")
                if (laces.isEmpty() || laces.last() == 255.toByte() || flags and 1 != 0) throw Unclear("kein Kopf")
                val length = if (body.size < 19) 0 else if (body[18] != 0.toByte()) 21 + body.u(9) else 19
                val kind = when {
                    body.has(0, "\u0001vorbis") && body.size == 30 -> false
                    body.has(0, "OpusHead") && length in 1..body.size -> true
                    else -> throw Unclear("unbekannte Art")          // FLAC in Ogg as well
                }
                if (opus != null && opus != kind) throw Unclear("mehrere Arten")
                opus = kind; serial = mark; stream++; number = 1; ended = false; held = Kept(if (kind) 1 else 2)
                if (kind) out.write(page(2, position, stream, 0, byteArrayOf(length.toByte()), body.copyOf(length)))
                else out.write(page(2, position, stream, 0, laces, body))
                continue
            }
            if (mark != serial || ended) throw Unclear("mehrere Spuren")
            val open = held
            if (open == null) {
                ended = flags and 4 != 0
                out.write(page(flags and 5, position, stream, number++, laces, body))
                continue
            }
            var place = 0
            for ((n, one) in laces.withIndex()) {
                val lace = one.toInt() and 255
                open.packets.last().write(body, place, lace)
                place += lace
                if (open.packets.last().size() > 32 shl 20) throw Unclear("Kopf zu groß")
                if (lace == 255) continue
                if (open.packets.size == open.wanted) {
                    if (n + 1 != laces.size) throw Unclear("Ton im Kopf")
                    for (made in heads(opus!!, open.packets.map { it.toByteArray() }, stream)) { out.write(made); number++ }
                    held = null
                    break
                }
                open.packets += ByteArrayOutputStream()
            }
        }
        if (held != null || opus == null) throw Unclear("kein Ton")
        return opus
    }

    /** The pages between the first one and the sound: an empty note, and what a Vorbis player needs. */
    private fun heads(opus: Boolean, held: List<ByteArray>, stream: Long): List<ByteArray> {
        val packets = if (opus) {
            if (!held[0].has(0, "OpusTags")) throw Unclear("kein Kopf")
            listOf(ascii("OpusTags") + ByteArray(8))
        } else {
            if (!held[0].has(0, "\u0003vorbis") || !held[1].has(0, "\u0005vorbis")) throw Unclear("kein Kopf")
            listOf(ascii("\u0003vorbis") + ByteArray(8) + 1.toByte(), held[1])
        }
        val laces = packets.map { p -> ByteArray(p.size / 255 + 1) { if (it < p.size / 255) -1 else (p.size % 255).toByte() } }.reduce(ByteArray::plus)
        val body = packets.reduce(ByteArray::plus)
        val found = mutableListOf<ByteArray>(); var on = 0; var place = 0
        for (n in laces.indices step 255) {
            val part = laces.copyOfRange(n, minOf(n + 255, laces.size))
            val length = part.sumOf { it.toInt() and 255 }
            found += page(on, ByteArray(8) { if (part.any { l -> l != (-1).toByte() }) 0 else -1 }, stream, 1 + found.size, part, body.copyOfRange(place, place + length))
            place += length
            on = if (part.last() == (-1).toByte()) 1 else 0
        }
        return found
    }

    // FLAC -----------------------------------------------------------------------------------------

    private val CRC8 = IntArray(256) { n -> var c = n; repeat(8) { c = if (c and 0x80 != 0) c shl 1 xor 0x107 else c shl 1 }; c and 0xFF }
    private val CRC16 = IntArray(256) { n -> var c = n shl 8; repeat(8) { c = if (c and 0x8000 != 0) c shl 1 xor 0x18005 else c shl 1 }; c and 0xFFFF }

    /** [number]: which frame it is, or with [varies] its first sample; [head]: how long its head is; [samples]: per channel. */
    private class Piece(val number: Long, val varies: Boolean, val samples: Int, val head: Int)

    /** The head of the FLAC frame at [at], right by its own sum; null: there is none. */
    private fun piece(data: Data, at: Int): Piece? {
        if (at + 9 > data.size || data[at] != 0xFF || data[at + 1] and 0xFE != 0xF8) return null
        val sizes = data[at + 2] shr 4; val rate = data[at + 2] and 15; val last = data[at + 3]
        if (sizes == 0 || rate == 15 || last shr 4 > 10 || last shr 1 and 7 == 3 || last and 1 != 0) return null
        var n = at + 4
        val lead = data[n++]
        val more = when { lead < 0x80 -> 0; lead < 0xC0 -> return null; lead < 0xE0 -> 1; lead < 0xF0 -> 2; lead < 0xF8 -> 3; lead < 0xFC -> 4; lead < 0xFE -> 5; lead == 0xFE -> 6; else -> return null }
        var number = if (more == 0) lead.toLong() else (lead and (0x3F shr more)).toLong()
        repeat(more) { val b = data[n++]; if (b and 0xC0 != 0x80) return null; number = number shl 6 or (b and 0x3F).toLong() }
        val samples = when (sizes) { 1 -> 192; in 2..5 -> 576 shl sizes - 2; 6 -> data[n++] + 1; 7 -> { n += 2; (data[n - 2] shl 8 or data[n - 1]) + 1 }; else -> 256 shl sizes - 8 }
        n += when (rate) { 12 -> 1; 13, 14 -> 2; else -> 0 }
        if (n >= data.size) return null
        var sum = 0
        for (i in at until n) sum = CRC8[sum xor data[i]]
        return if (sum == data[n]) Piece(number, data[at + 1] and 1 == 1, samples, n + 1 - at) else null
    }

    /** What describes the sound, then frame after frame: each has to add up, follow the one before and be followed by the next, by a tag or by the end. */
    private fun flac(data: Data, start: Int, out: OutputStream) {
        var at = start + 4
        if (at + 38 > data.size || data[at] and 127 != 0 || data[at + 1] != 0 || data[at + 2] != 0 || data[at + 3] != 34) throw Unclear("kein Kopf")
        val about = data.bytes(at + 4, at + 38)
        val total = (about.u(13) and 15).toLong() shl 32 or (about.u(14).toLong() shl 24) or (about.u(15).toLong() shl 16) or (about.u(16).toLong() shl 8) or about.u(17).toLong()
        while (true) {
            if (at + 4 > data.size) throw Unclear("abgeschnitten")
            val last = data[at] and 128 != 0
            val end = at + 4L + (data[at + 1] shl 16 or (data[at + 2] shl 8) or data[at + 3])
            if (end > data.size) throw Unclear("abgeschnitten")
            at = end.toInt()
            if (last) break
        }
        out.write(ascii("fLaC") + byteArrayOf(-128, 0, 0, 34) + about)
        var samples = 0L; var frames = 0L
        var one: Piece? = piece(data, at) ?: throw Unclear("kein Ton")
        while (one != null) {
            val here = one
            if (here.number != if (here.varies) samples else frames) throw Unclear("nicht in Folge")
            samples += here.samples; frames++
            var sum = 0; var n = at; var next: Piece? = null; var done = false
            while (n < data.size && !done) {
                sum = sum shl 8 and 0xFFFF xor CRC16[sum shr 8 xor data[n++]]
                if (sum != 0 || n - at < here.head + 3) continue
                next = piece(data, n)?.takeIf { it.varies == here.varies && it.number == if (it.varies) samples else frames }
                done = next != null || n == data.size || (total == 0L || samples == total) && (data.has(n, "TAG") && data.size - n == 128 || data.has(n, "APETAGEX") || data.has(n, "ID3"))
            }
            if (!done) throw Unclear("beschädigt")
            data.copy(at, n - at, out)
            at = n; one = next
        }
        if (total != 0L && samples != total) throw Unclear("nicht vollständig")
    }
}
