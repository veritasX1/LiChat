"""Previews of links in the window (569d76bb). Invented people and pages, a server in this process, nothing outside 127.0.0.1, only in an invisible
session."""
import base64
import io
import os
import threading
import time
from pathlib import Path
from wsgiref.simple_server import make_server

from PIL import Image, ImageDraw

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, texts, until, walk
from test_gui_farben import picture

from gi.repository import Adw, GLib, Gtk  # noqa: E402

from lichat import app as app_module, vorschau  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat_server.app import create_app  # noqa: E402

URL = "https://www.example.org/see"


def lake():
    image = Image.new("RGB", (1200, 630), "#9fd0ee")
    draw = ImageDraw.Draw(image)
    draw.polygon([(0, 380), (300, 160), (620, 380), (900, 210), (1200, 380)], fill="#5d7f61")
    draw.rectangle((0, 380, 1200, 630), fill="#2f6f9f")
    out = io.BytesIO()
    image.save(out, "PNG")
    return base64.b64encode(vorschau.small(out.getvalue())).decode()


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    max_, erika, lena = (Account.register(Path(SCRATCH) / n, url, server.store.create_invite(), n) for n in ("max", "erika", "lena"))
    erika.set_name("Erika", "Mustermann")
    cid, other = erika.start(["max"]), lena.start(["max"])
    erika.send(cid, "Wo treffen wir uns?")
    lena.send(other, "Hallo")
    max_.fetch()
    whole = {"url": URL, "titel": "Strandbad am See – Öffnungszeiten, Eintritt und Anfahrt", "text": "Baden, Boote und ein Kiosk. Im Sommer täglich von 9 bis 20 Uhr geöffnet.", "bild": lake()}
    asked, answer, wait = [], {"made": whole}, threading.Event()
    wait.set()

    def made(address):                       # no page is asked: what it would say
        asked.append(address)
        wait.wait(10)
        if isinstance(answer["made"], Exception):
            raise answer["made"]
        return answer["made"] and {**answer["made"], "url": address}
    vorschau.made = made
    app_module.DEFAULTS["erklaert"] = True
    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="io.github.veritasx1.LiChat.Vorschau")
    app.register(None)
    win = app_module.Window(app, account=max_, folder=max_.folder)
    win.present()
    settle(0.8)
    win.open_chat(cid)
    settle(0.4)
    last = lambda: max_.chats[cid]["messages"][-1]
    cards = lambda: [w for w in walk(win.bubbles) if w.has_css_class("lichat-link-card")]

    def write(text, at_once=False):
        """Sign by sign, or pasted."""
        for part in [text] if at_once else text:
            win.input.view.get_buffer().insert(win.input.view.get_buffer().get_end_iter(), part)      # set_text would be empty in between
        settle(0.2)

    # Off: nobody is asked, whatever is written
    write(f"Hier: {URL} ")
    write(URL, True)
    assert not asked and not win.preview_row.get_visible()
    win.input.set_text("")
    switch = win.lookup_action("linkvorschau")
    switch.change_state(GLib.Variant.new_boolean(True))
    settle(0.6)
    picture(win, "vorschau-1-frage.png")
    assert not win.settings["linkvorschau"] and not switch.get_state().get_boolean(), "erst nach der Antwort"
    win.link_preview_dialog.emit("response", "ja")
    win.link_preview_dialog.force_close()
    settle(0.4)
    assert win.settings["linkvorschau"] and switch.get_state().get_boolean()

    # Typed: only once it is finished – not at „https://www.example.org/s“
    write(f"Hier: {URL}")
    assert not asked
    write(" ")
    until(lambda: win.link_preview and win.link_preview["made"])
    assert asked == [URL] and win.preview_row.get_visible() and win.preview_title.get_label() == whole["titel"] and win.preview_host.get_label() == "www.example.org"
    write("um drei?")
    assert asked == [URL]
    settle(0.3)
    picture(win, "vorschau-2-schreiben.png")
    win.send()
    until(lambda: last().get("status") == "gesendet")
    assert last()["vorschau"] == whole and not win.preview_row.get_visible()
    until(cards)
    # The other side answers with one, too; the card says the computer, the click the whole address
    erika.fetch()
    assert erika.chats[cid]["messages"][-1]["vorschau"] == whole
    erika.send(cid, "Oder hier https://bad.example.org/", preview={"url": "https://bad.example.org/", "titel": "Freibad"})
    until(lambda: len(cards()) == 2)
    settle(0.5)
    picture(win, "vorschau-3-karten.png")
    assert "bad.example.org" in texts(cards()[1]) and all(c.get_width() <= 300 for c in cards()), [c.get_width() for c in cards()]
    cards()[0].emit("clicked")
    settle(0.4)
    assert win.link_dialog.get_body() == URL
    win.link_dialog.force_close()
    settle(0.3)

    # Pasted: at once. Left out: it stays out, also when writing goes on
    del asked[:]
    write(URL, True)
    until(lambda: win.link_preview and win.link_preview["made"])
    win.preview_leave.emit("clicked")
    write(" ja")
    assert asked == [URL] and not win.preview_row.get_visible()
    win.send()
    until(lambda: last()["text"] == f"{URL} ja")
    assert "vorschau" not in last()

    # Sent before it is ready: goes without, and what comes late does nothing
    wait.clear()
    write(URL, True)
    until(lambda: win.preview_row.get_visible())
    assert win.preview_title.get_label() == "Vorschau wird erstellt …"
    win.send()
    until(lambda: last()["text"] == URL)
    wait.set()
    settle(0.5)
    assert "vorschau" not in last() and not win.preview_row.get_visible()

    # Another conversation: it stays behind, and the draft that comes back asks nobody
    write(URL, True)
    until(lambda: win.link_preview and win.link_preview["made"])
    del asked[:]
    win.open_chat(other)
    settle(0.5)
    assert not win.preview_row.get_visible() and win.input.get_text() == ""
    win.open_chat(cid)
    settle(0.5)
    assert win.input.get_text() == URL and not asked and not win.preview_row.get_visible()

    # Changed address, no page, a page that breaks everything, an invitation, a spoiler
    win.input.set_text("")
    write(URL, True)
    until(lambda: win.link_preview and win.link_preview["made"])
    write("/x")
    assert not win.preview_row.get_visible()
    for broken in (None, RuntimeError("kaputt")):
        win.input.set_text("")
        answer["made"] = broken
        del asked[:]
        write(URL, True)
        until(lambda: asked and win.link_preview is None)
        write(" und")
        assert asked == [URL] and not win.preview_row.get_visible()
    answer["made"] = whole
    del asked[:]
    for text in ("https://chat.example.org/e/AB2C-DE3F-GH4J-KM5N", "https://example.org/login?token=x", f"||{URL}||", "http://www.example.org/", "https://192.0.2.1/"):
        win.input.set_text("")
        write(text, True)
        write(" ")
        assert not asked, text

    # Nothing on this side is asked for a card, and a picture that cannot be read only leaves the picture out
    win.input.set_text("")
    raw = base64.b64decode(whole["bild"])
    erika.send(cid, f"{URL} noch mal", preview={**whole, "bild": base64.b64encode(raw[:700]).decode()})
    until(lambda: len(cards()) == 3)
    assert not asked
    switch.change_state(GLib.Variant.new_boolean(False))
    write(URL, True)
    assert not asked and not win.settings["linkvorschau"]
    print("ALLES OK", flush=True)
    os._exit(0)


if __name__ == "__main__":
    main()
