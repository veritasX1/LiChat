package io.github.veritasx1.lichat

import android.view.Surface
import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.KeyVault
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import java.io.File
import java.nio.file.Files

/** What plays (ba78f4f4): one at a time, the next one follows, at the ear, once – with a player that makes no sound. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34])
class StimmeTest {
    private class Quiet(val file: File, val ear: Boolean, val over: () -> Unit) : Voices.Sound {
        override var playing = false; override var at = 0; override val length = 4000
        var speed = 0f; var closed = false; var surface: Surface? = null
        val bytes = file.readBytes()
        override fun start(speed: Float) { playing = true; this.speed = speed }
        override fun pause() { playing = false }
        override fun seek(ms: Int) { at = ms }
        override fun rate(speed: Float) { this.speed = speed }
        override fun show(surface: Surface?) { this.surface = surface }
        override fun close() { playing = false; closed = true }
        fun end() { playing = false; over() }
    }

    private lateinit var server: Process
    private lateinit var url: String
    private val invites = ArrayDeque<String>()
    private val root: File = Files.createTempDirectory("lichat-stimme").toFile()
    private val sounds = mutableListOf<Quiet>()
    private var problem: String? = null
    private var unplayable = false
    private lateinit var erika: Account
    private lateinit var bernd: Account
    private lateinit var cid: String
    private val voices by lazy { Voices(RuntimeEnvironment.getApplication(), { job, done -> done(runCatching(job).exceptionOrNull()?.message) }, { problem = it },
        { file, ear, over -> if (unplayable) error("kaputt") else Quiet(file, ear, over).also { sounds.add(it) } }) }

    @Before
    fun start() {
        val script = """
import sys
sys.path.insert(0, "${System.getProperty("lichat.server")}")
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIServer, WSGIRequestHandler, make_server
from lichat_server.app import create_app
class T(ThreadingMixIn, WSGIServer):
    daemon_threads = True
class Q(WSGIRequestHandler):
    def log_message(self, *a): pass
app = create_app("${File(root, "server").absolutePath}")
httpd = make_server("127.0.0.1", 0, app, server_class=T, handler_class=Q)
print(httpd.server_port, *[app.store.create_invite() for _ in range(3)], flush=True)
httpd.serve_forever()
"""
        server = ProcessBuilder("python3", "-c", script).redirectErrorStream(true).start()
        val first = server.inputStream.bufferedReader().readLine().split(" ")
        url = "http://127.0.0.1:${first[0]}"; invites.addAll(first.drop(1))
        erika = person("erika"); bernd = person("bernd")
        cid = erika.start(listOf("bernd")); bernd.fetch()
    }

    @After
    fun stop() { voices.close(); server.destroy(); root.deleteRecursively() }

    private fun person(name: String) = File(root, name).let { Account.register(it, url, invites.removeFirst(), name) { KeyVault.Plain.create(it) } }
    private fun messages(a: Account) = a.chat(cid).getJSONArray("messages").let { l -> (0 until l.length()).map { l.getJSONObject(it) } }.filter { it.has("anhang") }
    private fun say(n: Int, once: Boolean = false) { erika.sendAttachment(cid, boxed(200) { n.toByte() }, "Sprachnachricht.m4a", "audio/mp4", "sprache", 4.0, once = once); bernd.fetch() }
    private fun press(m: JSONObject) = voices.press(bernd, cid, m.getJSONObject("anhang"))

    @Test
    fun theNextUnheardFollows() {
        say(1); say(2); say(3, once = true)
        erika.fetch(); bernd.sendAttachment(cid, boxed(200) { 0 }, "Sprachnachricht.m4a", "audio/mp4", "sprache", 4.0); say(4)
        val list = messages(bernd)
        press(list[0])
        voices.nextSpeed(); assertEquals(1.5f, sounds[0].speed)
        press(list[0]); assertTrue(voices.paused); press(list[0]); assertFalse(voices.paused)
        sounds[0].end()
        assertEquals(list[1].getString("mid"), voices.now!!.mid); assertEquals("the speed stays", 1.5f, sounds[1].speed)
        assertTrue(sounds[0].closed); assertFalse("nothing readable stays", sounds[0].file.exists())
        sounds[1].end()
        assertEquals("not the one to be heard once, not my own", 4, sounds[2].bytes.last().toInt())
        sounds[2].end(); assertNull(voices.now); assertEquals(3, sounds.size); assertNull(Hub.playing)
        assertEquals("neu", bernd.onceState(list[2]))
        press(list[0]); assertEquals("heard already: nothing follows", 4, sounds.size); sounds[3].end(); assertNull(voices.now)
    }

    @Test
    fun onceCountsWhenItBegins() {
        say(1, once = true)
        val m = messages(bernd).single()
        unplayable = true; press(m)
        assertTrue(problem!!.contains("nicht abspielen")); assertEquals("neu", bernd.onceState(m))
        unplayable = false; press(m)
        assertEquals("geoeffnet", bernd.onceState(m)); assertTrue(sounds.single().playing)
        press(m); assertTrue("it can rest midway", voices.paused); press(m); assertEquals(1, sounds.size)
        sounds.single().end(); press(m)
        assertEquals("a second time not", 1, sounds.size); assertTrue(problem!!.contains("nicht mehr"))
        erika.fetch(); assertTrue(messages(erika).single().has("geoeffnet_von"))
    }

    @Test
    fun atTheEar() {
        say(1)
        press(messages(bernd).single())
        sounds[0].at = 1500
        voices.near(false); assertEquals("not near: nothing changes", 1, sounds.size)
        voices.near(true)
        assertTrue(sounds[0].closed); assertTrue(sounds[1].ear); assertTrue(sounds[1].playing); assertEquals(1500, sounds[1].at)
        sounds[1].at = 2500
        voices.near(false)
        assertFalse(sounds[2].ear); assertFalse("the room does not hear the rest", sounds[2].playing); assertEquals(2500, sounds[2].at); assertTrue(voices.paused)
        voices.toggle(); assertTrue(sounds[2].playing)
        sounds[2].end(); assertNull(voices.now)
    }

    @Test
    fun lapsesAndFallsSilent() {
        bernd.voiceExpires = true
        say(1); say(2)
        val list = messages(bernd)
        press(list[1]); assertFalse("not before its end", list[1].has("verfaellt_um"))
        sounds[0].end(); assertTrue(list[1].has("verfaellt_um"))
        bernd.keepVoice(cid, list[1].getString("mid")); assertFalse(list[1].has("verfaellt_um"))
        press(list[0])
        erika.unsend(cid, messages(erika)[0].getString("mid")); bernd.fetch()
        voices.check(bernd); assertNull("taken back: silent", voices.now); assertTrue(sounds[1].closed)
    }
}

/** Something that reads as an MP4 of [size] bytes: what is broken LiChat does not send. */
internal fun boxed(size: Int, fill: (Int) -> Byte) = java.nio.ByteBuffer.allocate(size).putInt(size).put("mdat".toByteArray()).put(ByteArray(size - 8, fill)).array()!!
