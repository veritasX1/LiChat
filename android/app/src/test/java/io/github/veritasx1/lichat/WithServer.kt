package io.github.veritasx1.lichat

import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.BackupFile
import io.github.veritasx1.lichat.core.Backups
import io.github.veritasx1.lichat.core.KeyVault
import io.github.veritasx1.lichat.core.LiChatException
import io.github.veritasx1.lichat.core.NewLink
import io.github.veritasx1.lichat.core.News
import io.github.veritasx1.lichat.core.b64
import io.github.veritasx1.lichat.core.shownCode
import io.github.veritasx1.lichat.core.unhex
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertTrue
import org.junit.Before
import java.io.BufferedReader
import java.io.File
import java.nio.file.Files

/** Real accounts with a real server on this computer – what SicherungTest and RollenTest have in common. */
abstract class WithServer {
    protected lateinit var server: Process
    protected lateinit var said: BufferedReader
    protected lateinit var url: String
    protected val root: File = Files.createTempDirectory("lichat-sicherung").toFile()
    protected val repo = File(System.getProperty("lichat.server")).parentFile
    protected val code by lazy { Backups.newCode() }

    @Before
    fun start() {
        root.mkdirs()          // stop() took it along
        val script = """
import sys, threading
sys.path.insert(0, "${File(repo, "server").absolutePath}")
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIServer, WSGIRequestHandler, make_server
from lichat_server.app import create_app
class T(ThreadingMixIn, WSGIServer):
    daemon_threads = True
class Q(WSGIRequestHandler):
    def log_message(self, *a): pass
app = create_app("${File(root, "server").absolutePath}")
store = app.store
broken = [None]
counted = []
down = [False]          # no answer worth anything until it is over
busy = [False]          # „wait ten minutes“
lost = [None]          # taken, but the answer is lost, once
hold = [None]; held, go = threading.Event(), threading.Event()          # one request stands still before the server sees it
only = [None]
not_to = [None]          # a device nothing may be sent to
no_order = [None]          # the list of changes of these conversations is out of reach
no_people = [False]          # whoever asks which devices somebody has gets no answer
def serve(e, s):
    counted.append(e["PATH_INFO"])
    if down[0]:
        s("503 weg", [("Content-Type", "application/json")]); return [b"{}"]
    if only[0] and not e["PATH_INFO"].startswith(only[0]):
        s("503 weg", [("Content-Type", "application/json")]); return [b"{}"]
    if not_to[0] and e["PATH_INFO"] == "/v1/messages" and e["REQUEST_METHOD"] == "POST":
        import io
        body = e["wsgi.input"].read(int(e.get("CONTENT_LENGTH") or 0)); e["wsgi.input"] = io.BytesIO(body)
        if not_to[0].encode() in body:
            s("403 nein", [("Content-Type", "application/json")]); return [b'{"fehler": "nein"}']
    if no_order[0] and e["REQUEST_METHOD"] == "POST" and no_order[0] in e["PATH_INFO"]:
        no_order.append(1); s("503 weg", [("Content-Type", "application/json")]); return [b"{}"]
    if no_people[0] and e["PATH_INFO"].startswith("/v1/users/"):
        s("503 weg", [("Content-Type", "application/json")]); return [b"{}"]
    if busy[0] and e["REQUEST_METHOD"] == "POST":
        s("429 zu viel", [("Content-Type", "application/json")]); return [b'{"warten": 600}']
    if hold[0] and e["PATH_INFO"] == hold[0] and e["REQUEST_METHOD"] == "POST":
        hold[0] = None; held.set(); go.wait(20)
    if lost[0] and e["PATH_INFO"] == lost[0] and e["REQUEST_METHOD"] == "POST":
        lost[0] = None; list(app(e, lambda *a: None))
        s("503 weg", [("Content-Type", "application/json")]); return [b"{}"]
    if broken[0] and e["PATH_INFO"].startswith(broken[0]) and e["REQUEST_METHOD"] in ("PUT", "POST"):
        broken[0] = None
        s("503 weg", [("Content-Type", "application/json")]); return [b"{}"]
    return app(e, s)
httpd = make_server("127.0.0.1", 0, serve, server_class=T, handler_class=Q)
print(httpd.server_port, flush=True)
threading.Thread(target=httpd.serve_forever, daemon=True).start()
for line in sys.stdin:
    print(eval(line), flush=True)
"""
        server = ProcessBuilder("python3", "-c", script).redirectError(ProcessBuilder.Redirect.to(File(root, "server.log"))).start()
        said = server.inputStream.bufferedReader()
        url = "http://127.0.0.1:${said.readLine()}"
    }

    @After
    fun stop() { server.destroy(); server.waitFor(); root.deleteRecursively() }          // not while it still writes

    protected fun serverSide(python: String): String {
        server.outputStream.apply { write((python + "\n").toByteArray()); flush() }
        return said.readLine()
    }

    protected fun person(name: String): Account = File(root, name).let { Account.register(it, url, serverSide("store.create_invite()"), name) { KeyVault.Plain.create(it) } }

    protected fun link(account: Account, name: String): Account {
        val new = NewLink(url)
        val waiting = Thread { new.agree(10, 50); new.confirmNumber() }.apply { start() }
        val request = account.requestLink(new.code, 10, 50)
        waiting.join()
        var done: Account? = null
        val finish = Thread { val folder = File(root, name); done = Account.linkFinish(folder, new, name, 10, 50) { KeyVault.Plain.create(folder) } }.apply { start() }
        account.confirmLink(request, 10, 50)
        finish.join()
        return done!!
    }

    protected fun group(vararg names: String): Pair<String, List<Account>> {
        val people = names.map { person(it) }
        val cid = people[0].start(names.drop(1), if (names.size > 2) "Kegeln" else "")
        round(*people.toTypedArray())
        return cid to people
    }

    protected fun round(vararg people: Account, times: Int = 3): Map<Account, List<News>> =
        (1..times).flatMap { people.map { p -> p to p.fetch() } }.groupBy({ it.first }, { it.second }).mapValues { it.value.flatten() }
    protected fun saveOf(a: Account, name: String = "s") = PlainBackup(File(root, "$name.lichatsicherung")).also { a.backups.write(it, code.key, code.salt) }
    /** [answer]: the person says at once that the other devices are theirs. */
    protected fun back(source: BackupFile, name: String = "neu", typed: String = shownCode(code.code), alone: Boolean = false, answer: Boolean = true): Account =
        File(root, name).let { folder -> Backups.comeBack(folder, source, typed, alone = alone) { KeyVault.Plain.create(folder) } }
            .also { new -> if (answer) new.backups.returned()?.let { (_, all) -> new.backups.confirmDevices(all) } }
    protected fun messages(a: Account, cid: String) = a.chat(cid).getJSONArray("messages").let { l -> (0 until l.length()).map { l.getJSONObject(it) } }
    protected fun lines(a: Account, cid: String) = messages(a, cid).filter { it.optBoolean("system") }.map { it.optString("text") }
    protected fun texts(a: Account, cid: String) = messages(a, cid).filter { !it.optBoolean("system") }.map { it.optString("text") }
    protected fun keys(a: Account, cid: String, name: String) = a.device.deviceKeys(cid.unhex(), name).map { b64(it) }.toSet()
    protected fun reads(sender: Account, readers: List<Account>, cid: String, text: String) {
        sender.send(cid, text)
        for (r in readers) assertTrue("${r.folder.name}: $text", text in r.fetch().map { it.text })
    }
    protected fun fails(job: () -> Unit): LiChatException = try { job(); null } catch (e: LiChatException) { e } ?: throw AssertionError("muss scheitern")
}
