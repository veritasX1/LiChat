"""Status on Ubuntu (7fb41993): the row of rings, looking (keys, holding, answering, at the end it closes), making one with text, photo
and clip, who sees it, who has seen it, off. Invented people, own pictures. Started like test_gui_lang.py; [--shots <folder>]"""
import io
import os
import subprocess
import threading
import time
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle

from gi.repository import Adw, Gdk, Gtk  # noqa: E402

from lichat import player, app as app_module  # noqa: E402
from lichat import status_view  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat_server.app import create_app  # noqa: E402
from test_gui_teilen import picture, walk  # noqa: E402


def drawn():
    from PIL import Image, ImageDraw
    image = Image.new("RGB", (900, 1200), "#7fb8d8")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 760, 900, 1200), fill="#d8c48a")
    draw.ellipse((620, 110, 780, 270), fill="#ffe27a")
    draw.polygon(((200, 760), (450, 380), (700, 760)), fill="#5a7d5a")
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def cells(win):
    return [c.status_name for c in status_view.children(win.status_box)]


def until(what, seconds=15):
    for _ in range(int(seconds / 0.2)):
        if what():
            return True
        settle(0.2)
    return False


def labels(root):
    return [w.get_label() for w in walk(root) if isinstance(w, Gtk.Label) and w.get_mapped()]


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def person(first):
        account = Account.register(Path(SCRATCH) / first, f"http://127.0.0.1:{httpd.server_port}", server.store.create_invite(), f"{first.lower()}.mustermann")
        account.set_name(first, "Mustermann")
        account.set_read_receipts(True)
        account.fetch()
        return account
    me, *others = [person(n) for n in ("Erika", "Max", "Lena", "Moritz")]
    for o in others:
        cid = me.start([o.username])
        o.fetch(), me.fetch(), o.fetch()
        o.send(cid, "Hallo"), me.send(cid, "Hallo")
        o.fetch(), me.fetch(), o.fetch()
    max_, lena, _ = others
    film = Path(SCRATCH) / "film.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=1920x1080:rate=10:duration=33", "-f", "lavfi", "-i", "sine=frequency=440:duration=33", "-shortest", "-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "ultrafast", "-threads", "2", "-metadata", "title=Geheim", str(film)], check=True)
    max_.publish_status("Guten Morgen! Heute geht es ans Meer.", "blau")
    max_.publish_status("Angekommen", data=drawn(), kind="bild")
    lena.publish_status("Der Kuchen ist fertig", "rosa")
    me.fetch()
    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="de.example.LiChatStatus")
    app.register()
    win = app_module.Window(app, account=me, folder=me.folder)
    win.present()
    settle(1)
    if win.get_visible_dialog():
        win.get_visible_dialog().force_close()
        settle(0.5)
    assert win.status_row.get_visible() and cells(win)[0] == me.username and set(cells(win)[1:]) == {max_.username, lena.username}, cells(win)
    picture(win, "reihe.png")

    # looking
    win.look_at_status(max_.username)
    view = win.status_viewer
    assert until(lambda: view.timer), labels(win)
    assert "Guten Morgen! Heute geht es ans Meer." in labels(view.view)
    picture(win, "text.png")
    view.key(None, Gdk.KEY_space)
    before = view.passed
    settle(1)
    assert view.held and view.passed == before, "held"
    view.key(None, Gdk.KEY_space)
    view.key(None, Gdk.KEY_Right)
    assert until(lambda: view.timer) and view.at == 1 and view.caption.get_label() == "Angekommen"
    picture(win, "foto.png")
    assert until(lambda: (max_.fetch(), all(s["gesehen"] for s in max_.my_statuses()))[1])
    view.answer.grab_focus()
    view.answer.set_text("Viel Spaß!")
    settle(0.3)
    assert "antwort" in view.held
    assert not view.key(None, Gdk.KEY_Left), "the arrow belongs to the text"
    view.reply()
    assert until(lambda: view.answer.get_text() == "")
    max_.fetch()
    assert any(m.get("text") == "Viel Spaß!" and m["antwort"]["gruppe"] == "Status" for c in max_.visible_chats().values() for m in c["messages"])
    status_view.SHOWN_S = 1.0
    view.show(1)
    assert until(lambda: win.status_viewer is None), "at the end it closes, Lena's does not start by itself"
    assert not me.statuses_of(lena.username)[0].get("gesehen")
    status_view.SHOWN_S = 6.0
    win.look_at_status(max_.username)
    view = win.status_viewer
    until(lambda: view.timer)
    view.go(-1)                                  # seen already: Max stands behind Lena now
    assert until(lambda: view.timer) and view.name == lena.username, view.name
    settle(1)
    view.go(1)
    assert until(lambda: view.timer) and view.name == max_.username, "the order stays although Lena's is seen now"
    view.dialog.close()
    assert until(lambda: win.status_viewer is None)
    assert not list(win.private_folder().glob("status-*"))

    # making one: the first time asks who sees it
    win.make_status()
    maker = win.status_maker
    settle(1)
    assert not maker.share.get_sensitive() and maker.note.get_visible()
    maker.text.get_buffer().set_text("Heute Abend Spiele bei uns, wer kommt?")
    next(d for d in walk(maker.colours) if isinstance(d, Gtk.ToggleButton) and d.get_tooltip_text() == "Grün").set_active(True)
    settle(0.5)
    picture(win, "neu.png")
    maker.publish()
    settle(1)
    dialog, ways, checks = win.audience_dialog
    ways["ausser"].set_active(True)
    checks[lena.username].set_active(True)
    settle(0.5)
    picture(win, "auswahl.png")
    dialog.emit("response", "ok")
    dialog.force_close()
    assert until(lambda: win.status_maker is None), maker.note.get_label()
    assert [s["an"] for s in me.my_statuses()] == [sorted([max_.username, others[2].username])]
    max_.fetch(), lena.fetch()
    assert max_.open_status(me.username, me.my_statuses()[0]["id"])["stil"] == "gruen" and not lena.status_people_with()
    max_.seen_status(me.username, me.my_statuses()[0]["id"])
    me.fetch()

    # words with more to them (048a8652): the same editor as on a photo, sent as a picture that says what is written on it
    from PIL import Image
    from lichat import bilder
    win.make_status()
    maker = win.status_maker
    settle(0.5)
    assert maker.why.get_visible() and maker.why.get_label().startswith("Schreib zuerst") and maker.note.get_visible()
    maker.text.get_buffer().set_text("Spieleabend bei uns\nab sieben")
    assert not maker.why.get_visible() and maker.share.get_sensitive()

    def design():
        maker.mark.emit("clicked")
        assert until(lambda: getattr(maker, "markup", None) is not None and maker.markup.get_mapped(), 20)
        settle(0.4)
        return maker.markup

    def ready(editor):
        editor.finish()
        assert until(lambda: not editor.get_mapped() and not maker.working, 30)
        settle(0.3)
        maker.markup = None
    ready(design())
    assert maker.board is None and maker.data is None and maker.written() == "Spieleabend bei uns\nab sieben", "unverändert bleibt es Text"
    editor = design()
    assert editor.chosen_mark() is not None and editor.aligns.get_visible() and "zuschneiden" not in editor.tool_buttons and editor.get_title() == "Text gestalten"
    editor.other_font(bilder.FONTS[1][1])
    editor.other_align("links")
    editor.other_ground("voll")
    editor.take_colour(bilder.COLOURS[3])
    editor.grow(1.2)
    settle(0.4)
    picture(editor, "gestalten.png")
    editor.ask_text(None, editor.chosen_mark())
    question, entry = editor.text_dialog
    assert entry.get_text() == "Spieleabend bei uns\nab sieben"
    entry.set_text("Spieleabend bei uns\nab acht")
    question.emit("response", "ok")
    question.force_close()
    settle(0.3)
    mark = editor.drawing.marks[0]
    assert (mark.text, mark.align, mark.ground, mark.font) == ("Spieleabend bei uns\nab acht", "links", "voll", bilder.FONTS[1][1])
    ready(editor)
    assert maker.board is not None and maker.kind == "bild" and not maker.field.get_visible() and maker.colours.get_visible()
    was = maker.data
    next(d for d in walk(maker.colours) if isinstance(d, Gtk.ToggleButton) and d.get_tooltip_text() == "Rosa").set_active(True)
    assert until(lambda: not maker.working and maker.data != was, 20)
    settle(0.4)
    picture(win, "gestaltet.png")
    # it can be changed again, and nothing is thrown away without a question
    editor = design()
    assert editor.drawing.marks[0] == mark
    ready(editor)
    maker.dialog.close()
    settle(0.4)
    assert maker.leaving is not None and win.status_maker is maker
    picture(win, "verwerfen.png")
    leaving = maker.leaving
    leaving.emit("response", "weiter")
    leaving.force_close()
    settle(0.3)
    maker.publish()
    assert until(lambda: win.status_maker is None, 30), maker.note.get_label()
    made = me.my_statuses()[-1]["id"]
    max_.fetch()
    seen = max_.open_status(me.username, made)
    assert (seen["art"], seen["text"], seen["beschreibung"]) == ("bild", "", "Spieleabend bei uns ab acht"), seen["beschreibung"]
    assert Image.open(io.BytesIO(seen["daten"])).size == bilder.BOARD
    me.delete_status([made])
    # given up after a yes
    win.make_status()
    maker = win.status_maker
    maker.text.get_buffer().set_text("Doch nicht")
    maker.dialog.close()
    settle(0.3)
    maker.leaving.emit("response", "weg")
    assert until(lambda: win.status_maker is None, 10)
    settle(0.3)

    # a clip: made small, cut, nothing about it told
    win.make_status()
    maker = win.status_maker
    maker.load(film)
    assert until(lambda: maker.data is not None, 90), maker.note.get_label()
    assert "30 Sekunden" in maker.note.get_label() and b"Geheim" not in maker.data
    settle(1)
    picture(win, "clip.png")
    maker.publish()
    assert until(lambda: win.status_maker is None, 30)
    max_.fetch()
    clip = max_.open_status(me.username, me.my_statuses()[1]["id"])
    check = Path(SCRATCH) / "clip.mp4"
    check.write_bytes(clip["daten"])
    size = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(check)], capture_output=True, text=True).stdout.strip()
    assert (size, clip["art"]) == ("1280,720", "clip") and 29 < clip["dauer"] <= 30, (size, clip["dauer"])

    # mine: who has seen it; the clip runs; deleting
    win.look_at_status(me.username)
    view = win.status_viewer
    assert until(lambda: view.timer) and view.seen_by.get_label() == "Gesehen von 1", view.seen_by.get_label()
    view.show_viewers()
    settle(1)
    assert any(t.startswith("Max Mustermann, ") for t in labels(view.viewers)) and "Kann ihn sehen" in labels(view.viewers), labels(view.viewers)
    picture(win, "gesehen.png")
    view.viewers.emit("response", "fertig")
    view.viewers.force_close()
    settle(0.5)
    view.go(1)
    assert until(lambda: view.media is not None and view.passed > 0.5, 20), (view.passed, view.media and view.media.get_error())
    picture(win, "clip_laeuft.png")
    view.ask_delete()
    settle(0.5)
    assert view.held == {"löschen"} and len(me.my_statuses()) == 2
    picture(win, "loeschen.png")
    view.asking.emit("response", "abbrechen")
    view.asking.force_close()
    settle(0.5)
    assert not view.held and len(me.my_statuses()) == 2, "not at the first click"
    # a clip whose picture is too large: said instead of played
    wide = Path(SCRATCH) / "breit.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=4112x160:rate=5:duration=0.6", "-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "ultrafast", str(wide)], check=True)
    view.stop()
    view.draw({"art": "clip", "text": "", "beschreibung": "", "stil": None, "daten": wide.read_bytes(), "dauer": 1})
    assert until(lambda: player.TOO_LARGE in labels(view.stage), 20), labels(view.stage)
    picture(win, "zu_gross.png")
    view.show(view.at)
    assert until(lambda: view.timer and view.media is not None, 20)
    view.ask_delete()
    view.asking.emit("response", "loeschen")
    assert until(lambda: len(me.my_statuses()) == 1)
    view.dialog.close()
    settle(1)
    assert not list(win.private_folder().glob("status-*"))

    # hiding somebody, the settings, off
    win.worker.do(lambda: me.mute_status(max_.username), lambda *_: win.fill_list())
    assert until(lambda: max_.username not in cells(win))
    win.show_status_settings()
    settle(1)
    dialog, switch, rest = win.status_dialog
    assert "Ausgeblendet: Max Mustermann" in labels(rest), labels(rest)
    picture(win, "einstellungen.png")
    switch.set_active(False)
    settle(1)
    assert win.status_ask.get_default_response() == "behalten"
    win.status_ask.close()                  # Esc (e1a70e45): nothing goes, and the switch is back on
    settle(1)
    assert me.status_wanted and me.my_statuses() and switch.get_active() and switch.get_state()
    switch.set_active(False)
    settle(1)
    win.status_ask.emit("response", "loeschen")
    win.status_ask.force_close()
    assert until(lambda: not me.status_wanted and not me.my_statuses() and not win.status_row.get_visible())
    dialog.force_close()
    settle(0.5)
    print("ALLES OK", flush=True)


if __name__ == "__main__":
    main()
    os._exit(0)
