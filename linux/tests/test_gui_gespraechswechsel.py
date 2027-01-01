"""A window over the conversation with Erika is still open – the file chooser, a question, a menu – and a click on a notification opens the one
with Paul. Whatever is chosen then belongs to Erika, and nothing may reach Paul (e4c3cca, found with Michelle). Invented people, a
server in this process, only in an invisible session. Every way is tried, also after one failed."""
import contextlib
import gzip
import io
import json
import subprocess
import sys
import threading
import traceback
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, until

from PIL import Image
from gi.repository import Adw, Gdk, Gio, GObject, Gtk  # noqa: E402

from lichat import app as app_module  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat.recorder import Overload  # noqa: E402
from lichat_server.app import create_app  # noqa: E402

BLUE = (0, 0, 255)


class Chosen:
    """What a Gtk.FileDialog answers."""
    def __init__(self, paths): self.paths = paths
    def open_multiple_finish(self, _result): return self
    def get_n_items(self): return len(self.paths)
    def get_item(self, i): return Gio.File.new_for_path(str(self.paths[i]))


class SlowClipboard:
    """The program a picture was copied in takes its time."""
    def __init__(self, texture=None, paths=()):
        self.texture, self.files, self.answer = texture, [Gio.File.new_for_path(str(p)) for p in paths], None

    def get_clipboard(self): return self
    def get_formats(self): return Gdk.ContentFormats.new_for_gtype(Gdk.Texture if self.texture else Gdk.FileList)
    def stop_emission_by_name(self, _name): pass
    def read_texture_async(self, _c, answer): self.answer = answer
    def read_value_async(self, _t, _p, _c, answer): self.answer = answer
    def read_texture_finish(self, _r): return self.texture
    def read_value_finish(self, _r): return self
    def get_files(self): return self.files


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    erika, paul, me = (Account.register(Path(SCRATCH) / name, url, server.store.create_invite(), name) for name in ("erika", "paul", "max"))
    for name in ("nina", "otto", "paula"):
        Account.register(Path(SCRATCH) / name, url, server.store.create_invite(), name)
    me.set_file_names(True)
    hers, his = erika.start(["max"]), paul.start(["max"])
    erika.send(hers, "Hallo Max")
    paul.send(his, "Hallo von Paul")
    me.fetch()
    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="io.github.veritasx1.LiChat.Wechsel")
    app.register(None)
    app_module.DEFAULTS["erklaert"] = True            # no question of the first start over it
    win = app_module.Window(app, account=me, folder=Path(SCRATCH) / "max")
    win.present()
    settle(0.8)

    files = Path(SCRATCH) / "dateien"
    files.mkdir()
    note, photo, moving = files / "notiz.txt", files / "bild.png", files / "hallo.tgs"
    note.write_text("nur für Erika")
    Image.new("RGB", (400, 300), BLUE).save(photo)
    moving.write_bytes(gzip.compress(json.dumps({"tgs": 1, "v": "5.5.2", "fr": 60, "ip": 0, "op": 60, "w": 512, "h": 512, "layers": []}).encode()))
    tone = files / "ton.m4a"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=3", "-c:a", "aac", str(tone)], check=True)
    texture = Gdk.Texture.new_from_filename(str(photo))

    def sent(cid):
        return [m for m in me.chats[cid]["messages"] if m["from"] == "max"]

    def names(cid):
        return [(m.get("anhang") or {}).get("name") for m in sent(cid)]

    def waiting(cid):
        """What waits in the input there (b29a8fec): any file, nothing goes by itself."""
        assert not sent(cid)
        return [p["name"] for p in me.draft_photos(cid)]

    def kinds(cid):
        return [(m.get("anhang") or {}).get("art") for m in sent(cid)]

    def to_paul():
        """What a click on his notification does."""
        win.open_chat(his)
        settle(0.3)
        assert win.current == his

    def chooser():
        asked, real = {}, Gtk.FileDialog.open_multiple
        Gtk.FileDialog.open_multiple = lambda _d, _parent, _cancel, answer: asked.update(answer=answer)
        try:
            win.choose_attachment()
        finally:
            Gtk.FileDialog.open_multiple = real
        return asked["answer"]

    def staged():
        win.stage_paths([photo])
        until(lambda: len(win.staged) == 1)
        until(lambda: len(me.draft_photos(hers)) == 1)

    # ---- the ways

    def file_chooser():
        answer = chooser()
        to_paul()
        answer(Chosen([note]), None)
        until(lambda: waiting(hers) == ["notiz.txt"])
        assert not win.staged and "Die Datei wartet im Gespräch „erika“" in win.notice.get_label(), win.notice.get_label()

    def photo_chooser():
        answer = chooser()
        to_paul()
        answer(Chosen([photo]), None)
        until(lambda: len(me.draft_photos(hers)) == 1)
        assert not win.staged and "wartet im Gespräch „erika“" in win.notice.get_label(), win.notice.get_label()

    def chooser_from_a_new_message():
        """Nobody chosen yet: said before anything is chosen, and it goes nowhere."""
        win.start_composing()
        with contextlib.suppress(KeyError):
            chooser()
            raise AssertionError("gefragt, obwohl niemand da ist")
        assert not sent(hers) and "An wen?" in win.notice.get_label()

    def begun(*people):
        """The conversation with just these."""
        return next((c for c, chat in me.chats.items() if set(chat["roster"]) == {"max", *people}), None)

    def first_a_file():
        """f7ee5e73: a file as the very first message; what was typed waits there, also when another conversation is open by then."""
        win.start_composing()
        win.to_entry.set_text("nina")
        win.input.set_text("Schau mal")
        answer = chooser()
        answer(Chosen([note]), None)
        until(lambda: begun("nina") and [s.name for s in win.staged] == ["notiz.txt"])
        assert win.current == begun("nina") and not win.composing and win.input.get_text() == "Schau mal" and not sent(begun("nina"))
        win.send()
        until(lambda: names(begun("nina")) == ["notiz.txt"] and sent(begun("nina"))[0]["text"] == "Schau mal")
        win.start_composing()
        win.to_entry.set_text("nina, erika")
        answer = chooser()
        to_paul()
        answer(Chosen([note]), None)
        until(lambda: begun("nina", "erika") and waiting(begun("nina", "erika")) == ["notiz.txt"])
        assert win.current == his and not sent(his)

    def first_a_photo():
        win.start_composing()
        win.to_entry.set_text("otto")
        chooser()(Chosen([photo]), None)
        until(lambda: begun("otto") and win.current == begun("otto") and len(win.staged) == 1)
        win.send()
        until(lambda: kinds(begun("otto")) == ["bild"])

    def first_a_sticker():
        win.start_composing()
        win.to_entry.set_text("otto@gibt.es.nicht")
        sid = me.stickers.add_own(moving.read_bytes())
        win.send_sticker(sid)
        until(lambda: win.notice.get_visible() and not win.beginning)
        assert win.composing and win.current is None          # nobody there: nothing went out, it can be put right
        win.to_entry.set_text("paula")
        win.send_sticker(sid)
        until(lambda: begun("paula") and kinds(begun("paula")) == ["sticker"])

    def as_sticker():
        win.take_files([moving])
        dialog = win.as_sticker_dialog
        to_paul()
        dialog.emit("response", "sticker")
        until(lambda: kinds(hers) == ["sticker"])
        dialog.force_close()

    def sticker_as_file():
        win.take_files([moving])
        dialog = win.as_sticker_dialog
        to_paul()
        dialog.emit("response", "datei")
        until(lambda: waiting(hers) == ["hallo.tgs"])
        dialog.force_close()

    def sticker_away_before_it_was_read():
        to_paul()
        win.take_files([moving], cid=hers)            # pasted in hers, read only now (e1a70e45)
        dialog = win.as_sticker_dialog
        dialog.emit("response", "datei")
        until(lambda: waiting(hers) == ["hallo.tgs"])
        dialog.force_close()

    def pasted_picture():
        clip = SlowClipboard(texture=texture)
        win.on_paste(clip)
        to_paul()
        clip.answer(clip, None)
        until(lambda: len(me.draft_photos(hers)) == 1)

    def pasted_files():
        clip = SlowClipboard(paths=[note, photo])
        win.on_paste(clip)
        to_paul()
        clip.answer(clip, None)
        until(lambda: waiting(hers) == ["notiz.txt", "bild.png"])

    def dropped_then_away():
        value = GObject.Value(Gdk.FileList, Gdk.FileList.new_from_list([Gio.File.new_for_path(str(p)) for p in (note, photo)])).get_value()
        win.on_drop(None, value, 0, 0)
        to_paul()
        until(lambda: waiting(hers) == ["notiz.txt", "bild.png"])

    def later():
        me.set_draft(his, "Entwurf für Paul")
        win.input.set_text("Später für Erika")
        win.ask_later()
        dialog, _typed, chosen = win.later_dialog
        to_paul()
        chosen(dialog, "zeit0")
        until(lambda: [(m["text"], m.get("status")) for m in sent(hers)] == [("Später für Erika", "geplant")])
        settle(0.3)
        assert win.input.get_text() == "Entwurf für Paul" and me.draft(hers) == ""
        dialog.force_close()

    def recording():
        """A pretended microphone. Changed while it runs, and once more after it stopped."""
        class Pretended:
            running, paused, seconds, overload = False, False, 3.0, Overload()
            def start(self): self.running = True; return True
            def stop(self, keep=True): self.running = False; return (tone.read_bytes(), 3.0, [5] * 20) if keep else None
        real, win.recorder = getattr(win, "recorder", None), Pretended()
        try:
            win.record()
            assert win.record_label.get_label() == "Aufnahme  0:03"
            to_paul()
            assert win.record_label.get_label() == "Aufnahme  0:03, für erika", win.record_label.get_label()
            win.end_recording(True)
            until(lambda: kinds(hers) == ["sprache"])
        finally:
            win.recorder = real

    def marked_up():
        staged()
        win.mark_up(win.staged[0])
        until(lambda: win.markup is not None and win.markup.get_visible())
        markup = win.markup
        until(lambda: markup.canvas.get_width() > 100)
        scale, left, top = markup.frame()
        markup.tool_buttons["rechteck"].set_active(True)
        markup.begin(left + 20 * scale, top + 20 * scale)
        markup.go_on(left + 200 * scale, top + 150 * scale)
        markup.end(left + 380 * scale, top + 280 * scale)
        to_paul()
        markup.finish()
        until(lambda: [p["marked"] for p in me.draft_photos(hers)] == [True])
        colours = Image.open(io.BytesIO(me.draft_photos(hers)[0]["data"])).convert("RGB").getcolors(1 << 20)
        assert len(colours) > 5, "what was drawn is in it"

    def one_time():
        staged()
        dialog = win.photo_options(0)
        to_paul()
        win.photo_dialog[1].set_active(True)
        dialog.emit("response", "fertig")
        until(lambda: [p["once"] for p in me.draft_photos(hers)] == [True])
        dialog.force_close()

    def been_away_and_back():
        staged()
        dialog = win.photo_options(0)
        to_paul()
        win.open_chat(hers)
        until(lambda: len(win.staged) == 1)
        win.photo_dialog[1].set_active(True)
        dialog.emit("response", "fertig")
        until(lambda: [p["once"] for p in me.draft_photos(hers)] == [True])
        assert win.staged[0].once
        dialog.force_close()

    def menus_close():
        """A click in the drawer sends at once, to whoever is open."""
        for show in (lambda: win.attachment_menu(win.attach_button), lambda: win.sticker_drawer(win.attach_button)):
            menu = show()
            settle(0.3)
            assert menu.get_visible()
            to_paul()
            assert not menu.get_visible()
            win.open_chat(hers)
            settle(0.2)

    def poll():
        win.make_poll()
        assert win.poll_maker.cid == hers
        maker = win.poll_maker
        to_paul()
        maker.question.set_text("Wann?")
        maker.rows[0].set_text("Heute")
        maker.rows[1].set_text("Morgen")
        settle(0.2)
        maker.send.emit("clicked")
        until(lambda: len(sent(hers)) == 1)

    def forwarded():
        message = me.chats[hers]["messages"][0]
        win.ask_forward(hers, message)
        dialog, targets = win.forward_dialog
        assert hers not in targets
        dialog.force_close()

    failed, only = [], sys.argv[1:]            # names of ways: only those
    for way in (file_chooser, photo_chooser, chooser_from_a_new_message, first_a_file, first_a_photo, first_a_sticker, as_sticker, sticker_as_file, sticker_away_before_it_was_read, pasted_picture, pasted_files, dropped_then_away,
                later, recording, marked_up, one_time, been_away_and_back, menus_close, poll, forwarded):
        if only and way.__name__ not in only:
            continue
        win.open_chat(hers)
        settle(0.2)
        before = len(me.chats[his]["messages"])
        try:
            way()
            settle(0.3)
            assert len(me.chats[his]["messages"]) == before and not me.draft_photos(his), "etwas liegt bei Paul"
            print("ok    ", way.__name__, flush=True)
        except Exception:
            failed.append(way.__name__)
            print("FEHLER", way.__name__, traceback.format_exc(limit=-2).replace("\n", " | ")[-300:], flush=True)
        # everything as before for the next one
        if getattr(win, "markup", None) is not None:
            win.markup.destroy()
            win.markup = None
        while win.get_visible_dialog() is not None:
            win.get_visible_dialog().force_close()
            settle(0.2)
        for cid in (his, hers):
            win.open_chat(cid)
            settle(0.4)
            win.set_staged([])
            win.input.set_text("")
            settle(0.6)
            me.set_draft_photos(cid, [])
            me.chats[cid]["messages"] = [m for m in me.chats[cid]["messages"] if m["from"] != "max"]
    print("FEHLER: " + ", ".join(failed) if failed else "ALLES OK", flush=True)
    win.stop()
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
