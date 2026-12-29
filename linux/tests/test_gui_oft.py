"""Card 1ad92bf0: what one opens often has to go when it is closed – menus, the photo, the settings. A menu whose key handler held the row that
held the emoji chooser that held the menu kept 16 MB each time, and nobody saw it. Invented people, a server in this process, never a real screen."""
import base64
import gc
import io
import os
import re
import sys
import threading
import time
from pathlib import Path

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, until, walk
from wsgiref.simple_server import make_server

from gi.repository import Adw, Gtk
from PIL import Image

from lichat import app as app_module, bilder, photo_view
from lichat.account import Account
from lichat_server.app import create_app

ROUNDS, MOST_MB = 6, 2.0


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
    app = Adw.Application(application_id="io.github.veritasx1.LiChat.Oft")
    app.register(None)
    window = app_module.Window(app, account=erika, folder=Path(SCRATCH) / "erika")
    window.set_setting("erklaert", True)
    window.present()
    settle(1)
    if window.get_visible_dialog():
        window.get_visible_dialog().force_close()          # the explanation at the first start: else it is what close() closes
    window.open_chat(cid)
    until(lambda: len(window.full_images) == len({m["anhang"]["id"] for m in messages if (m.get("anhang") or {}).get("art") == "bild"}), 60)
    settle(1)
    def only(name):
        return getattr(window, name)

    def right_click(widget, name):
        found = widget.observe_controllers()
        next(c for c in (found.get_item(i) for i in range(found.get_n_items())) if isinstance(c, Gtk.GestureClick) and c.get_button() == 3).emit("pressed", 1, 1.0, 1.0)
        return only(name)

    def dialog(job):
        job()
        until(window.get_visible_dialog)
        return window.get_visible_dialog()

    def other_window(job):
        before = set(map(hash, Gtk.Window.list_toplevels()))
        job()
        until(lambda: any(hash(w) not in before for w in Gtk.Window.list_toplevels()))
        return next(w for w in Gtk.Window.list_toplevels() if hash(w) not in before)

    def button_menu(button):
        button.popup()
        return button.get_popover()

    def emoji():
        """„+“ in the menu of a message, the chooser really open."""
        window.message_menu(cid, last, window.bubble_of[last["mid"]])
        settle(0.2)
        next(w for w in walk(window.open_menu) if isinstance(w, Gtk.MenuButton)).popup()
        settle(0.6)
        return window.open_menu

    def in_use(ref):
        """Still there with something in it, hanging somewhere, or held by LiChat (more names than one only known here)."""
        thing, own = ref(), Gtk.Popover()
        return thing is not None and (not isinstance(thing, Gtk.Popover) or thing.get_child() is not None or thing.get_parent() is not None
                                      or sys.getrefcount(thing) > sys.getrefcount(own))

    last = messages[-1]
    mine = next(m for m in reversed(messages) if m["from"] == "erika")
    photo_message = next(m for m in messages if (m.get("anhang") or {}).get("art") == "bild")
    menu_buttons = [w for w in walk(window) if isinstance(w, Gtk.MenuButton) and w.get_mapped()]
    print("Menüknöpfe:", [(b.get_tooltip_text(), b.get_icon_name()) for b in menu_buttons], flush=True)
    ways = {
        "Menü der Nachricht": lambda: (window.message_menu(cid, last, window.bubble_of[last["mid"]]), window.open_menu)[1],
        "Emoji-Auswahl": emoji,
        "Menü in der Gesprächsliste": lambda: right_click(window.list.get_row_at_index(0), "row_menu"),
        "Menü des angehefteten Gesprächs": lambda: right_click(window.pins.get_first_child().get_child(), "row_menu"),
        "Anhang-Menü": lambda: (window.attachment_menu(window.input), window.plus_menu)[1],
        "Sticker": lambda: window.sticker_drawer(window.input),
        "Foto-Ansicht": lambda: other_window(lambda: window.view_photo(photo_message["anhang"])),
        "Foto zeichnen": lambda: other_window(lambda: photo_view.MarkupWindow(window, bilder.Drawing(Image.open(io.BytesIO(large)).convert("RGB")), lambda *_: None, lambda *_: None).present()),
        "Medien": lambda: other_window(lambda: window.show_media(cid)),
        "Info": lambda: dialog(lambda: window.show_message_info(cid, mine)),
        "Kontakt": lambda: dialog(window.show_contact),
        **{f"Einstellung {name}": lambda name=name: dialog(lambda: window.activate_action("win." + name, None))
           for name in ("toene", "darstellung", "status", "name", "geraete", "sicherung", "speicher", "kurzbefehle", "ueber")},
    }
    for button in menu_buttons:
        ways[f"Knopf {button.get_tooltip_text() or button.get_icon_name()}"] = lambda b=button: button_menu(b)
    bad = []
    for name, way in ways.items():
        if os.environ.get("NUR") and not re.search(os.environ["NUR"], name):
            continue
        gone, watched = [], []

        def once():
            thing = way()
            settle(0.35)
            if not name.startswith("Knopf"):
                thing.weak_ref(lambda: gone.append(1))
                watched.append(thing.weak_ref())
            if isinstance(thing, Gtk.Popover):
                thing.popdown()
            elif isinstance(thing, Gtk.Window):
                thing.close()
            else:
                thing.force_close()
            settle(0.35)
        try:
            once(), once()
            gc.collect()
            was = memory()
            for _ in range(ROUNDS):
                once()
            settle(0.3)
            gc.collect()
            settle(0.1)
        except Exception as error:
            bad.append(f"{name}: {error!r}")
            print("FEHLER", bad[-1], flush=True)
            if window.get_visible_dialog():
                window.get_visible_dialog().force_close()
            continue
        each = (memory() - was) / ROUNDS
        stay = 0 if name.startswith("Knopf") else ROUNDS + 2 - len(gone)
        print(f"{name}: {each:.1f} MB je Mal, {stay} von {ROUNDS + 2} noch da", flush=True)
        # that the bare windows stay is only said: without what is in them they are small. So with an empty popover, closed and hanging nowhere,
        # that only GTK still holds: now and then one stays (3 of 100, half an MB in all), whatever LiChat does.
        stay = sum(1 for ref in watched if in_use(ref))
        if each > MOST_MB or stay > ROUNDS // 2 and name in ("Menü in der Gesprächsliste", "Anhang-Menü", "Sticker"):
            bad.append(f"{name}: {each:.1f} MB, {stay} noch da")
    window.stop()
    print("ALLES OK" if not bad else "BLEIBT: " + "; ".join(bad), flush=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
