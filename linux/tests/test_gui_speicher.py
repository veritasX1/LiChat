"""Cards 1ad92bf0 and 6f90a68c: what is redrawn must go again. Every kind of message, the list, a pinned chat and the menus,
redrawn many times; counted are the widgets themselves (weak_ref reports their end). Invented people, a server in this
process, never a real screen – started like test_gui_lang.py."""
import base64
import gc
import io
import sys
import threading
import time
from pathlib import Path

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, until, walk
from wsgiref.simple_server import make_server

from gi.repository import Adw, Gtk
from PIL import Image

from lichat import app as app_module
from lichat.account import Account
from lichat_server.app import create_app

ROUNDS = 25


def photo(width, height, colour, kind="JPEG"):
    out = io.BytesIO()
    Image.effect_noise((width, height), 60).convert("RGB").save(out, kind) if colour is None else Image.new("RGB", (width, height), colour).save(out, kind)
    return out.getvalue()


def memory():
    return next(int(line.split()[1]) / 1024 for line in open("/proc/self/status") if line.startswith("RssAnon"))


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    erika, bernd, erna = (Account.register(Path(SCRATCH) / n, url, server.store.create_invite(), n) for n in ("erika", "bernd", "erna"))
    cid, other = bernd.start(["erika", "erna"]), erna.start(["erika"])
    bernd.send(cid, "Hallo")
    erna.send(other, "Hallo")
    erika.fetch()
    small, large, face = photo(320, 240, "teal"), photo(4000, 3000, None), photo(512, 512, "orange", "PNG")
    now, messages = int(time.time()) - 9000, []
    for n in range(60):
        m = {"from": ("erika", "bernd")[n % 2], "text": f"Testnachricht {n}", "at": now + n * 60, "mid": f"{n:016x}", "status": "gesendet"}
        if n % 6 == 1:
            m |= {"text": "", "anhang": {"id": f"bild{n % 4}", "art": "bild", "name": "b.jpg", "mime": "image/jpeg", "groesse": 9,
                                         "vorschau": base64.b64encode(small).decode()}}
        elif n % 6 == 2:
            m |= {"text": "", "anhang": {"id": f"ton{n}", "art": "sprache", "name": "s.m4a", "dauer": 4, "groesse": 9}}
        elif n % 6 == 3:
            m |= {"bearbeitet": [{"text": "vorher"}], "reaktionen": {"erika": "👍"}}
        elif n % 6 == 4:
            m["text"] = "🎉"
        elif n % 6 == 5:
            m |= {"text": "Geheim ||und mehr||"} | ({"effekt": "tinte"} if n % 12 == 5 else {})
        messages.append(m)
    with erika.lock:
        erika.chats[cid]["messages"] = messages
        erika.chats[other]["angeheftet"] = True
        erika.save()
    loads = []
    erika.open_attachment = lambda info: (loads.append(info["id"]), large)[1]
    erika.picture = lambda _user: face

    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="io.github.veritasx1.LiChat.Speicher")
    app.register(None)
    window = app_module.Window(app, account=erika, folder=Path(SCRATCH) / "erika")
    window.set_setting("erklaert", True)
    window.present()
    settle(1)
    window.open_chat(cid)
    until(lambda: len(window.full_images) == len({m["anhang"]["id"] for m in messages if (m.get("anhang") or {}).get("art") == "bild"}), 60)
    settle(1)
    alive, known = {}, set()

    def count(where):
        for widget in list(walk(where))[1:]:          # the container itself stays
            if hash(widget) in known:
                continue              # still the same one: an unchanged bubble stays (0032c287)
            known.add(hash(widget))
            kind = type(widget).__name__
            alive[kind] = alive.get(kind, 0) + 1

            def gone(*_, k=kind, h=hash(widget)):
                alive[k] -= 1
                known.discard(h)
            widget.weak_ref(gone)

    def menus():
        """Each kind of menu once, closed again."""
        bubble = window.bubble_of[messages[-1]["mid"]]
        window.message_menu(cid, messages[-1], bubble)
        settle(0.05)
        window.open_menu.popdown()
        edited = next(w for w in walk(window.bubbles) if isinstance(w, Gtk.Button) and w.get_label() == "Bearbeitet")
        settle(0.2)
        edited.emit("clicked")
        settle(0.2)
        window.versions_menu.popdown()
        settle(0.2)
        for widget in (window.list.get_row_at_index(0), window.pins.get_first_child().get_child()):
            found = widget.observe_controllers()
            found = [found.get_item(i) for i in range(found.get_n_items())]
            click = next(c for c in found if isinstance(c, Gtk.GestureClick) and c.get_button() == 3)
            click.emit("pressed", 1, 1.0, 1.0)
            settle(0.05)
            window.row_menu.popdown()
            settle(0.2)
        window.message_menu(cid, messages[-1], bubble)            # this one is still open at the next redraw
        settle(0.05)

    def redraw():
        window.clear_transcript()               # everything built anew – unchanged it would stay (0032c287)
        for row in window.list_rows.values():
            row.shows = None
        window.show_conversation()
        window.fill_list()
        for where in (window.bubbles, window.list, window.pins):
            count(where)

    redraw()
    settle(0.3)
    base, start = sum(alive.values()), memory()
    print(f"einmal gezeichnet: {base} Widgets, {start:.0f} MB, größtes Foto {max(t.get_width() for t in window.full_images.values())} px")
    for n in range(1, ROUNDS + 1):
        if "ohne-menue" not in sys.argv:
            menus()
        redraw()
        settle(0.15)
        gc.collect()
        if n == 5:
            early = memory()
        if n in (1, 5, 15, ROUNDS):
            print(f"{n:3} × neu gezeichnet: {sum(alive.values())} Widgets, {memory():.0f} MB", flush=True)
    settle(0.5)
    gc.collect()
    assert memory() < early + 60, f"{early:.0f} MB nach 5, {memory():.0f} MB nach {ROUNDS} Mal"          # a menu that stays is not among the counted
    left = {k: v for k, v in alive.items() if v > 0}
    good = sum(alive.values()) <= base * 1.1
    if not good:
        print("übrig:", sorted(left.items(), key=lambda x: -x[1])[:12])
    if hasattr(app_module, "BUBBLE_PIXELS"):
        assert max(t.get_width() for t in window.full_images.values()) <= app_module.BUBBLE_PIXELS
        # after a switch the photos of other chats stay only up to the limit, and come back when the chat is opened again
        for n in range(app_module.IMAGES_KEPT + 5):
            window.full_images[f"alt{n}"] = None
        window.open_chat(other)
        settle(0.3)
        assert len(window.full_images) == app_module.IMAGES_KEPT and "bild1" not in window.full_images, list(window.full_images)
        n = len(loads)
        window.open_chat(cid)
        until(lambda: "bild1" in window.full_images, 30)
        settle(1)
        assert len(loads) - n <= 4, "Fotos werden im Kreis geladen"
    # closed, LiChat runs on without its window: what is free goes back to the system by itself
    lump = [bytes(1000) for _ in range(60000)]           # small pieces, as drawing leaves them behind
    keep = lump[::500]
    del lump
    before = memory()
    window.set_setting("hintergrund", True)
    while window.get_visible_dialog():
        window.get_visible_dialog().force_close()          # the explanation at the first start: else it is what close() closes
        settle(0.4)
    window.close()
    settle(0.3)                          # GTK closes in a moment of its own
    assert not window.get_visible()
    settle(4)
    print(f"Fenster zu: {before:.0f} MB, danach {memory():.0f} MB", flush=True)
    assert memory() < before - 25, "nichts zurückgegeben"
    del keep
    window.stop()
    print("bestanden" if good else "NICHT bestanden")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
