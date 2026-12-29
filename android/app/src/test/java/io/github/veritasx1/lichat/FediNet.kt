package io.github.veritasx1.lichat

import io.github.veritasx1.lichat.core.Account
import io.github.veritasx1.lichat.core.KeyVault
import java.io.BufferedReader
import java.io.File

/** The real server with its bridge, and the made-up other server of server/tests/test_fediverse.py; a line said to it is run there. */
class FediNet(private val root: File) {
    private val repo = File(System.getProperty("lichat.server")).parentFile
    private val max = "https://b.test/users/max"
    private val server: Process
    private val said: BufferedReader
    private val url: String

    init {
        val script = """
import contextlib, io, json, sys, threading, types, time
from pathlib import Path
sys.path[:0] = ["${File(repo, "server").absolutePath}", "${File(repo, "server/tests").absolutePath}", "${File(repo, "linux").absolutePath}"]
import lichat
lichat.lichat_core = sys.modules["lichat.lichat_core"] = types.ModuleType("lichat_core")
import test_fediverse as t
from lichat_server.app import create_app
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIServer, WSGIRequestHandler, make_server
class T(ThreadingMixIn, WSGIServer):
    daemon_threads = True
class Q(WSGIRequestHandler):
    def log_message(self, *a): pass
t.setUpModule()
class S:
    call, note, post = (vars(t.FediverseTest)[n] for n in ("call", "note", "post"))
s = S()
s.clock, s.log, s.other = time.time, io.StringIO(), t.Other(Path("${root.absolutePath}"))
s.app = create_app("${root.absolutePath}/server", address="lichat.test", federation={}, bridge={"LICHAT_FEDIVERSE": "alle", "LICHAT_OEFFENTLICH": "https://chat.lichat.test",
    "LICHAT_FEDIVERSE_TESTNETZ": str(s.other.ca), "LICHAT_FEDIVERSE_TESTZIELE": ",".join(f"{h}=127.0.0.1:{s.other.http.server_port}" for h in t.HOSTS)})
for name in ("max", "lisa"): s.other.person(name)
def me(): return s.app.bridge.actor_id(s.app.bridge.person("erika")["kennung"])
def note(text="Hallo Erika", **more): return s.post(me(), s.note(me(), text, **more))
def gone(number=1): return s.post(me(), {"id": "x", "type": "Delete", "actor": "$max", "to": me(), "object": {"id": f"$max/statuses/{number}", "type": "Tombstone"}})
def there(): return json.dumps([json.loads(g[3]) for g in s.other.got])
http = make_server("127.0.0.1", 0, s.app, server_class=T, handler_class=Q)
threading.Thread(target=http.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
print(http.server_port, flush=True)
for line in sys.stdin:
    print(eval(line), flush=True)
"""
        server = ProcessBuilder("python3", "-c", script).redirectError(ProcessBuilder.Redirect.to(File(root, "server.log"))).start()
        said = server.inputStream.bufferedReader()
        url = "http://127.0.0.1:" + (said.readLine() ?: throw AssertionError(File(root, "server.log").readText()))
    }

    fun stop() { server.destroy(); server.waitFor(); root.deleteRecursively() }

    fun there(python: String): String {
        server.outputStream.apply { write((python + "\n").toByteArray()); flush() }
        return said.readLine() ?: throw AssertionError(File(root, "server.log").readText())
    }

    fun person(name: String): Account {
        val file = File(root, "geraete/$name")
        return Account.register(file, url, there("s.app.store.create_invite()"), name) { KeyVault.Plain.create(file) }.also { it.fetch() }
    }
}
