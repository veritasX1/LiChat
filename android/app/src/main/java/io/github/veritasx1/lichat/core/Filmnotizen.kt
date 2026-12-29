package io.github.veritasx1.lichat.core

import java.io.RandomAccessFile

/** Some cameras write time and model between the pictures themselves (SEI, 930e680d), where a copied track keeps them. Each such note becomes filler of the same
 *  length, so nothing else in the file moves. Captions and HDR details that stand only there go with them. H.264 and HEVC; other kinds of film stay as they are. */
internal object Filmnotizen {
    /** A file or bytes in memory. */
    interface Place { val size: Long; fun read(at: Long, into: ByteArray, count: Int); fun write(at: Long, bytes: ByteArray) }
    class InMemory(private val data: ByteArray) : Place {
        override val size get() = data.size.toLong()
        override fun read(at: Long, into: ByteArray, count: Int) { System.arraycopy(data, at.toInt(), into, 0, count) }
        override fun write(at: Long, bytes: ByteArray) { System.arraycopy(bytes, 0, data, at.toInt(), bytes.size) }
    }
    class InFile(private val file: RandomAccessFile) : Place {
        override val size = file.length()
        override fun read(at: Long, into: ByteArray, count: Int) { file.seek(at); file.readFully(into, 0, count) }
        override fun write(at: Long, bytes: ByteArray) { file.seek(at); file.write(bytes) }
    }

    private class Part(val type: String, val from: Int, val to: Int)
    private class Reader(val b: ByteArray) {
        fun u8(at: Int) = b[at].toInt() and 255
        fun u16(at: Int) = u8(at) shl 8 or u8(at + 1)
        fun u32(at: Int) = (u16(at).toLong() shl 16) or u16(at + 2).toLong()
        fun name(at: Int) = String(b, at, 4, Charsets.ISO_8859_1)
        fun parts(from: Int, to: Int): List<Part> { val all = mutableListOf<Part>(); var at = from
            while (at + 8 <= to) { var size = u32(at); var head = 8; if (size == 1L) { size = (u32(at + 8) shl 32) or u32(at + 16 - 4); head = 16 }; if (size == 0L) size = (to - at).toLong()
                broken(size < head || at + size > to); all += Part(name(at + 4), at + head, at + size.toInt()); at += size.toInt() }
            return all }
    }
    private fun broken(yes: Boolean) { if (yes) throw IllegalArgumentException("MP4 kaputt") }

    /** @return whether every picture track was of a kind that is known here. */
    fun remove(film: Place): Boolean {
        var known = true
        val head = ByteArray(16); var at = 0L
        while (at + 8 <= film.size) {
            film.read(at, head, minOf(16L, film.size - at).toInt()); val h = Reader(head)
            var size = h.u32(0); val type = h.name(4); if (size == 1L) size = (h.u32(8) shl 32) or h.u32(12); if (size == 0L) size = film.size - at
            broken(size < 8 || at + size > film.size || type == "moof")          // in pieces: LiChat makes none of these
            if (type == "moov") { broken(size > 64 shl 20); val moov = ByteArray(size.toInt()); film.read(at, moov, moov.size); known = tracks(film, Reader(moov), at) }
            at += size
        }
        return known
    }

    private fun tracks(film: Place, m: Reader, moovAt: Long): Boolean {
        var known = true
        fun Part.inside(type: String) = m.parts(from, to).firstOrNull { it.type == type }
        for (trak in m.parts(8, m.b.size).filter { it.type == "trak" }) {
            val table = trak.inside("mdia")?.inside("minf")?.inside("stbl") ?: continue; val kinds = table.inside("stsd") ?: continue
            var hevc = false; var length = 0
            for (entry in m.parts(kinds.from + 8, kinds.to)) for (config in if (entry.to - entry.from >= 78 && entry.type in FILMS) m.parts(entry.from + 78, entry.to) else emptyList()) when (config.type) {
                "avcC" -> { length = (m.u8(config.from + 4) and 3) + 1; hevc = false }
                "hvcC" -> { length = (m.u8(config.from + 21) and 3) + 1; hevc = true; config(film, m, config, moovAt) }
            }
            val shows = trak.inside("mdia")?.inside("hdlr")?.let { m.name(it.from + 8) } == "vide"
            if (length == 0 && shows) known = false
            if (length != 0) samples(m, table.inside("stsz"), table.inside("stsc"), table.inside("stco") ?: table.inside("co64")) { at, size -> sample(film, at, size, length, hevc) }
        }
        return known
    }
    private val FILMS = setOf("avc1", "avc2", "avc3", "avc4", "hvc1", "hev1", "dvh1", "dvhe", "dva1", "dvav")

    /** An HEVC film's head may hold such notes too. Their list goes, an empty box takes the place. */
    private fun config(film: Place, m: Reader, box: Part, moovAt: Long) {
        val kept = java.io.ByteArrayOutputStream().apply { write(m.b, box.from, 22) }; var count = 0; var at = box.from + 23
        val lists = java.io.ByteArrayOutputStream()
        repeat(m.u8(box.from + 22)) { val start = at; val type = m.u8(at) and 63; val nals = m.u16(at + 1); at += 3; repeat(nals) { at += 2 + m.u16(at) }; broken(at > box.to)
            if (type != 39 && type != 40) { lists.write(m.b, start, at - start); count++ } }
        if (count == m.u8(box.from + 22)) return
        kept.write(count); lists.writeTo(kept); val size = 8 + kept.size(); val left = box.to - box.from + 8 - size; broken(left < 8)
        fun box(size: Int, type: String) = java.nio.ByteBuffer.allocate(8).putInt(size).put(type.toByteArray(Charsets.ISO_8859_1)).array()
        film.write(moovAt + box.from - 8, box(size, "hvcC") + kept.toByteArray() + box(left, "free") + ByteArray(left - 8))
    }

    private fun samples(m: Reader, sizes: Part?, chunks: Part?, places: Part?, each: (Long, Long) -> Unit) {
        broken(sizes == null || chunks == null || places == null); sizes!!; chunks!!; places!!
        val same = m.u32(sizes.from + 4); val all = m.u32(sizes.from + 8); val wide = places.type == "co64"; val runs = m.u32(chunks.from + 4).toInt(); var n = 0L; var run = 0
        for (c in 0 until m.u32(places.from + 4).toInt()) {
            while (run + 1 < runs && m.u32(chunks.from + 8 + 12 * (run + 1)) <= c + 1) run++
            var at = if (wide) (m.u32(places.from + 8 + 8 * c) shl 32) or m.u32(places.from + 12 + 8 * c) else m.u32(places.from + 8 + 4 * c)
            for (k in 0 until m.u32(chunks.from + 8 + 12 * run + 4)) { if (n >= all) return; val size = if (same != 0L) same else m.u32(sizes.from + 12 + (4 * n).toInt()); each(at, size); at += size; n++ }
        }
        broken(n < all)
    }

    private val eight = ByteArray(8)
    @Synchronized
    private fun sample(film: Place, from: Long, size: Long, length: Int, hevc: Boolean) {
        var at = from; val end = from + size; broken(end > film.size)
        while (at < end) {
            broken(at + length > end); film.read(at, eight, length); var nal = 0L; for (i in 0 until length) nal = (nal shl 8) or (eight[i].toLong() and 255); at += length; broken(at + nal > end)
            if (nal > 0) { film.read(at, eight, 1); val first = eight[0].toInt() and 255; val head = if (hevc) 2 else 1
                if (if (hevc) (first shr 1 and 63).let { it == 39 || it == 40 } else first and 31 == 6) film.write(at, ByteArray(nal.toInt()) { -1 }.also {
                    if (hevc) { it[0] = (38 shl 1).toByte(); if (nal > 1) it[1] = 1 } else it[0] = 12; if (nal > head) it[nal.toInt() - 1] = 0x80.toByte() }) }
            at += nal
        }
    }
}
