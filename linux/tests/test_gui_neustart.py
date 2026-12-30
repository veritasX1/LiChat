"""An update put in place while LiChat runs in the background: opening the window again starts the new one – but not while
something is going on. main() itself, only the last step (exec) is written down instead of done. Never a real screen."""
import os
import threading
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle

from gi.repository import GLib  # noqa: E402

from lichat import VERSION, app as app_module  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat_server.app import create_app  # noqa: E402


def main():
    headless_only()
    init = Path(SCRATCH) / "init.py"
    major, minor = VERSION.split(".")[:2]
    later = f"{major}.{int(minor) + 1}"
    for text, newer in ((f'VERSION = "{VERSION}"', False), ('VERSION = "0.9.99"', False), ('VERSION = "1.0.75"', False), (f'VERSION = "{VERSION}.100"', True),
                        (f'VERSION = "{later}"', True), ("kaputt", False)):
        init.write_text(text + "\n")
        assert app_module.newer_here(file=init) is newer, text
    assert app_module.newer_here(file=Path(SCRATCH) / "fehlt") is False
    app_module.AUTOSTART.parent.mkdir(parents=True, exist_ok=True)
    app_module.AUTOSTART.write_text("[Desktop Entry]\nIcon=mail-message-new\nX-GNOME-Autostart-enabled=false\n")
    app_module.tidy_autostart()
    assert app_module.AUTOSTART.read_text() == f"[Desktop Entry]\nIcon={app_module.APP_ID}\nX-GNOME-Autostart-enabled=false\n"

    # the starter's entry after an update: completed once, only the one of install.sh
    entry = Path(SCRATCH) / "programme" / "LiChat.desktop"
    entry.parent.mkdir()
    ours = f"[Desktop Entry]\nName=LiChat\nExec={Path.home()}/.local/bin/lichat\nIcon=x\n"
    entry.write_text(ours)
    assert app_module.tell_desktop_links(entry) and not app_module.tell_desktop_links(entry)
    done = entry.read_text()
    assert done == ours.replace("bin/lichat\n", "bin/lichat %u\nMimeType=x-scheme-handler/lichat;\n"), done
    script = (Path(app_module.__file__).parent.parent / "install.sh").read_text()
    assert "Exec=$HOME/.local/bin/lichat %u\nMimeType=x-scheme-handler/lichat;\n" in script, "wie frisch eingerichtet"
    for own in (ours.replace("/lichat\n", "/lichat --hintergrund\n"), done.replace("MimeType=x-scheme-handler/lichat;\n", ""), "kaputt"):
        entry.write_text(own)
        assert not app_module.tell_desktop_links(entry) and entry.read_text() == own
    assert not app_module.tell_desktop_links(entry.with_name("fehlt.desktop")) and not list(entry.parent.glob("*.neu"))

    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    folder = Path(SCRATCH) / "max"
    Account.register(folder, f"http://127.0.0.1:{httpd.server_port}", server.store.create_invite(), "max")
    (folder / "einstellungen.json").write_text('{"erklaert": true, "hintergrund": true}')
    os.environ["LICHAT_ORDNER"] = str(folder)
    started, steps = [], []
    app_module.os.execv = lambda *a: started.append(a)
    made = []
    real = app_module.App.__init__

    def init_app(self, *a, **k):
        real(self, *a, **k)
        made.append(self)
    app_module.App.__init__ = init_app

    def play():
        app = made[0]
        settle(1)
        window = app.window
        window.close()
        settle(0.5)
        assert not window.get_visible(), "läuft im Hintergrund weiter"
        app.activate()
        settle(0.5)
        assert window.get_visible() and not app.again, "ohne Update bleibt alles, wie es war"
        app_module.newer_here = lambda: True
        app.activate()
        assert not app.again, "ein offenes Fenster startet nie neu"
        window.close()
        settle(0.5)
        hold = threading.Event()
        window.worker.do(hold.wait)
        app.activate()
        settle(0.3)
        assert window.get_visible() and not app.again, "nicht mitten im Senden"
        hold.set()
        settle(0.5)
        window.close()
        settle(0.5)
        steps.append("bis zum Neustart")
        app.activate()
        return False

    def guarded():
        try:
            return play()
        except BaseException:
            import traceback
            traceback.print_exc()
            os._exit(1)
    GLib.timeout_add(1500, guarded)
    app_module.main(["main.py"])
    assert steps and len(started) == 1, (steps, started)
    assert started[0][1][1].endswith("linux/main.py") and "--hintergrund" not in started[0][1], started
    print("ALLES OK", flush=True)


if __name__ == "__main__":
    main()
    os._exit(0)
