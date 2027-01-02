package io.github.veritasx1.lichat

import io.github.veritasx1.lichat.core.Lizenzen
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.File

/** 161e53c3: whatever is named on the page has its whole text there. */
class LizenzenTest {
    private val root = File("../../")
    private val all = Lizenzen(File(root, "shared/lizenzen/LIZENZEN-DRITTER.txt").readText())
    private val parts = all.groups.flatMap { it.second }

    @Test
    fun everyPartHasItsText() {
        assertEquals(listOf("ANDROID-APP", "SCHRIFTEN", "OBERFLÄCHE", "KERN"), all.groups.map { it.first })
        for (p in parts) { assertTrue(p.name, all.text(p).sumOf { it.length } > 200); assertTrue(p.name, p.licence.isNotEmpty()) }
        assertEquals(parts.size, parts.map { it.key }.toSet().size)
    }

    @Test
    fun everyLibraryIsThere() {
        for (line in File(root, "tools/lizenzen/android.txt").readLines().filter { it.isNotBlank() }) line.replaceAfterLast(':', "").dropLast(1).let { n -> assertTrue(n, parts.any { it.name.startsWith("$n ") }) }
        for (n in listOf("openmls ", "ggwave", "Rust-Standardbibliothek", "LiMaterial")) assertTrue(n, parts.any { it.name.startsWith(n) })
        assertTrue(all.text(parts.first { it.name.startsWith("Reed-Solomon") }).any { "Mike Lubinets" in it })          // part of ggwave, with a licence of its own (f529a0e0)
        val calls = all.text(parts.first { it.name.startsWith("io.github.webrtc-sdk") })
        assertTrue(calls.any { "The WebRTC project authors" in it } && calls.any { "PATENTS" in it || "patent" in it } && calls.size > 1000)
    }

    /** Red after a new library or version: bring tools/lizenzen/android.txt up to date, then tools/lizenzen.py. */
    @Test
    fun theListIsWhatIsInThePackage() {
        val packed = System.getProperty("lichat.bestandteile").orEmpty().split(",").filter { it.isNotEmpty() }
        assertTrue("no list from the build", packed.isNotEmpty())
        val listed = File(root, "tools/lizenzen/android.txt").readLines().filter { it.isNotBlank() }
        // "9999.0-empty…" is Guava's empty placeholder: nothing in it that could be named
        assertEquals(packed.filterNot { ":9999.0-empty" in it }.sorted().joinToString("\n"), listed.sorted().joinToString("\n"))
    }
}
