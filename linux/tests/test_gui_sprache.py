"""Voice messages (ba78f4f4) in a real window with invented people: the bar in every conversation, the speed, the next one by itself,
a pause while recording, the microphone held. A test tone instead of the microphone, and nothing sounds."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from wsgiref.simple_server import make_server

os.environ["LICHAT_MIKROFON"] = "audiotestsrc is-live=true wave=sine"
os.environ["LICHAT_LAUTSPRECHER"] = "fakesink sync=true"
os.environ["LICHAT_KAMERA"] = "videotestsrc is-live=true pattern=ball"            # never the real one
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_gui_teilen import SCRATCH, Account, Adw, Gtk, Quiet, Threading, app_module, create_app, headless_only, picture, settle, walk  # noqa: E402,F401
import test_gui_teilen  # noqa: E402
from gi.repository import GLib  # noqa: E402
from lichat import klartext, rund  # noqa: E402
from lichat.recorder import TOO_LOUD, Overload, Recorder  # noqa: E402


def until(ready, seconds=12, why=""):
    end = time.monotonic() + seconds
    while not ready():
        assert time.monotonic() < end, why
        settle(0.05)


def source(pipeline):
    """The made-up microphone in it."""
    return next(e for e in pipeline.children if e.get_factory().get_name() == "audiotestsrc")


def length(data):
    with tempfile.NamedTemporaryFile(suffix=".m4a", dir=SCRATCH) as f:
        f.write(data)
        f.flush()
        said = subprocess.run(["ffprobe", "-v", "error", "-show_format", "-of", "json", f.name], capture_output=True, check=True).stdout
    return float(json.loads(said)["format"]["duration"])


def main():
    headless_only()
    server = create_app(str(Path(SCRATCH) / "server"))
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    max_, erika, paul = (Account.register(Path(SCRATCH) / n, url, server.store.create_invite(), n) for n in ("max", "erika", "paul"))
    with_max, with_paul = erika.chat_with("max"), max_.chat_with("paul")
    max_.send(with_paul, "Hallo Paul")
    tone = Path(SCRATCH) / "ton.m4a"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=3", "-c:a", "aac", str(tone)], check=True)
    long = Path(SCRATCH) / "lang.m4a"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=8", "-c:a", "aac", str(long)], check=True)
    for file, seconds in ((long, 8.0), (tone, 3.0), (tone, 3.0)):
        erika.send_attachment(with_max, file.read_bytes(), "Sprachnachricht.m4a", "audio/mp4", "sprache", duration=seconds)
    max_.fetch()
    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="de.example.LiChatSprache")
    app.register()
    win = app_module.Window(app, account=max_, folder=max_.folder)
    win.present()
    win.open_chat(with_max)
    settle(1)
    if win.get_visible_dialog() is not None:
        win.get_visible_dialog().force_close()
        settle(0.5)
    voices = [m for m in max_.chats[with_max]["messages"] if m.get("anhang")]
    assert len(voices) == 3 and not win.bar.get_visible()

    def toggle(m):
        return next(w for w in walk(win.bubble_of[m["mid"]]) if isinstance(w, Gtk.Button) and w.has_css_class("lichat-voice-button"))

    def dots():
        return sum(w.has_css_class("lichat-unheard") and w.get_visible() for w in walk(win.bubbles))
    assert dots() == 3

    # from everywhere: play, go to another conversation, stop it there
    toggle(voices[0]).emit("clicked")
    until(lambda: win.voice is not None and win.voice["media"].get_timestamp() > 200_000, why="it plays")
    assert win.bar.get_visible() and win.bar_name.get_label() == "erika" and toggle(voices[0]).get_label() == "⏸" and dots() == 2
    picture(win, "sprache-1-gespraech.png")
    win.open_chat(with_paul)
    settle(0.3)
    assert win.bar.get_mapped() and win.voice["media"].get_playing(), "leaving does not stop it"
    picture(win, "sprache-2-anderswo.png")
    win.bar_toggle.emit("clicked")
    held = win.voice["media"].get_timestamp()
    settle(0.5)
    assert abs(win.voice["media"].get_timestamp() - held) < 60_000 and win.bar_toggle.get_tooltip_text() == "Abspielen"

    # the speed: 1.5 and 2 times, from where it is, and the way back
    win.bar_rate.emit("clicked")
    assert win.bar_rate.get_label() == "1,5×"
    win.bar_rate.emit("clicked")
    assert win.bar_rate.get_label() == "2×"
    settle(0.3)
    assert abs(win.voice["media"].get_timestamp() - held) < 150_000, (held, win.voice["media"].get_timestamp())
    start, at = time.monotonic(), win.voice["media"].get_timestamp()
    win.bar_toggle.emit("clicked")
    settle(0.7)
    quick = (win.voice["media"].get_timestamp() - at) / 1e6 / (time.monotonic() - start)
    assert 1.5 < quick < 2.4, quick

    # the next one she sent plays by itself, at the same speed; the last one ends it
    until(lambda: win.voice is not None and win.voice["mid"] == voices[1]["mid"] and win.voice["media"].get_timestamp() > 100_000, why="the next one")
    assert win.voice["media"].rate == 2.0
    path = win.voice["path"]
    assert path.exists()
    until(lambda: win.voice is not None and win.voice["mid"] == voices[2]["mid"], why="and the last")
    assert not path.exists(), "nothing readable stays behind"
    until(lambda: win.voice is None and not win.bar.get_visible(), why="then silence")
    win.open_chat(with_max)
    settle(0.3)
    assert dots() == 0

    # heard before: only that one, and ✕ and closing the window end it
    toggle(voices[1]).emit("clicked")
    until(lambda: win.voice is not None and win.voice["media"].get_playing())
    win.open_chat(with_paul)
    win.voice_bar_there = win.bar.get_first_child().get_next_sibling()
    win.voice_bar_there.emit("clicked")
    assert win.current == with_max, "a click on the name goes there"
    win.close()
    settle(0.3)
    assert not win.voice["media"].get_playing(), "no window, no sound"
    win.present()
    settle(0.3)
    win.bar.get_last_child().emit("clicked")
    assert win.voice is None and not win.bar.get_visible() and toggle(voices[1]).get_label() == "▶"

    # a pause while recording leaves no gap: in the time shown, in the file, in the wave
    win.record()
    settle(1.0)
    win.record_pause.emit("clicked")
    rest = win.recorder.seconds
    settle(1.5)
    assert win.recorder.seconds == rest and win.record_label.get_label().startswith("Pausiert")
    picture(win, "sprache-3-pause.png")
    levels = len(win.recorder.levels)
    win.record_pause.emit("clicked")
    settle(1.0)
    assert len(win.recorder.levels) > levels and win.record_label.get_label().startswith("Aufnahme")
    win.recording_pressed()
    data, seconds, _bars = win.recorded
    assert 1.8 < seconds < 2.8 and abs(length(data) - seconds) < 0.4, (seconds, length(data))
    win.end_recording(send=False)

    # cb527b9b – closing the window while recording: the microphone stops (no window, no microphone) and what was caught is kept, like ■
    win.record()
    settle(1.2)
    assert win.recorder_running()
    win.close()
    settle(1.5)
    assert not win.recorder_running(), "the microphone must not run on without a window"
    assert win.recorded is not None, "what was recorded is kept, not thrown away"
    win.present()
    win.open_chat(with_max)
    win.end_recording(send=False)

    recorder = Recorder()                       # ended while it rests: the file is whole as well
    assert recorder.start()
    settle(0.9)
    recorder.pause()
    settle(0.6)
    data, seconds, _bars = recorder.stop()
    assert seconds < 1.3 and abs(length(data) - seconds) < 0.4, (seconds, length(data))

    # the microphone at its limit: said once while recording; a single clap is not
    clap = Overload()
    for loud in (0.3, 1.0, 1.0, *[0.3] * 30, 1.0):
        clap.heard(loud)
    assert not clap.found
    win.show_notice(None)
    win.record()
    settle(1.0)
    assert not win.notice.get_visible(), "nicht zu laut"
    source(win.recorder.pipeline).set_property("volume", 1.0)
    until(lambda: win.notice.get_visible() and win.notice.get_label() == TOO_LOUD, 4, "kein Hinweis")
    picture(win, "sprache-5-zu-laut.png")
    win.show_notice(None)
    settle(0.6)
    assert not win.notice.get_visible(), "nur einmal je Aufnahme"
    win.end_recording(send=False)

    # held: letting go keeps it for hearing first, pulled to the left it is gone; a short click records as before
    drag = win.mic_drag
    drag.emit("drag-begin", 5.0, 5.0)
    settle(1.3)
    assert win.recorder_running() and win.mic.get_mapped() and not win.record_send.get_visible()
    picture(win, "sprache-4-gehalten.png")
    drag.emit("end", None)
    assert not win.recorder_running() and win.recorded is not None and win.record_send.get_visible() and not win.record_pause.get_visible()
    win.end_recording(send=False)
    drag.emit("drag-begin", 5.0, 5.0)
    settle(1.0)
    drag.emit("drag-update", -120.0, 0.0)
    assert "Loslassen zum Verwerfen" in win.record_label.get_label()
    drag.emit("end", None)
    assert not win.recorder_running() and win.recorded is None and win.input.get_visible() and win.mic.get_visible()
    drag.emit("drag-begin", 5.0, 5.0)
    drag.emit("end", None)
    settle(0.6)
    assert not win.recorder_running(), "too short to be held"
    win.mic.emit("clicked")
    assert win.recorder_running() and win.record_send.get_visible() and win.record_pause.get_visible()
    win.end_recording(send=False)
    assert not list(klartext.private().glob("*-sprache.m4a"))
    assert not max_.chats[with_max]["messages"][3:], "nothing was sent"

    # to be heard once (f095): chosen beside the recording; the other side hears it once, and nothing of it is left
    def last(account, cid=with_max):
        return account.chats[cid]["messages"][-1]

    def once_button(m):
        return next(w for w in walk(win.bubble_of[m["mid"]]) if isinstance(w, Gtk.Button))
    win.record()
    settle(1.0)
    win.recording_pressed()
    win.record_once.set_active(True)
    picture(win, "sprache-5-einmal-waehlen.png")
    win.end_recording(send=True)
    until(lambda: (last(max_).get("anhang") or {}).get("einmal") and last(max_)["status"] == "gesendet", why="sent")
    settle(0.3)
    assert "Einmal anhören" in once_button(last(max_)).get_child().get_label()
    erika.fetch()
    assert erika.once_state(last(erika)) == "neu"
    erika.once_opened(with_max, last(erika)["mid"])
    max_.fetch()
    win.show_conversation()
    settle(0.3)
    assert "Angehört" in once_button(last(max_)).get_child().get_label()
    win.record()
    assert not win.record_once.get_active(), "chosen anew each time"
    win.end_recording(send=False)

    erika.send_attachment(with_max, tone.read_bytes(), "Sprachnachricht.m4a", "audio/mp4", "sprache", duration=3.0, once=True)
    max_.fetch()
    win.show_conversation()
    settle(0.3)
    message = last(max_)
    assert message["anhang"]["einmal"] and "Einmal anhören" in once_button(message).get_child().get_label()
    picture(win, "sprache-6-einmal.png")
    win.voice_rate = 1.0
    once_button(message).emit("clicked")
    until(lambda: win.voice is not None and win.voice["media"].get_timestamp() > 200_000, why="it plays")
    assert max_.once_state(message) == "geoeffnet" and "Anhalten" in once_button(message).get_child().get_label()
    once_button(message).emit("clicked")
    settle(0.2)
    assert "Weiter anhören" in once_button(message).get_child().get_label() and once_button(message).get_can_target(), "a pause is allowed"
    path = win.voice["path"]
    win.close_voice()
    assert not path.exists() and "Angehört" in once_button(message).get_child().get_label() and not once_button(message).get_can_target()
    until(lambda: erika.fetch() is not None and "max" in (last(erika).get("geoeffnet_von") or {}), why="she learns it")

    # gone two minutes after hearing (f096): off at first; „Behalten“ keeps it
    def heard(m):
        toggle(m).emit("clicked")
        until(lambda: win.voice is not None and win.voice["mid"] == m["mid"], why="it plays")
        win.voice["media"].seek(2_600_000)
        until(lambda: win.voice is None, why="to its end")
        settle(0.3)
    win.voice_rate = 2.0
    heard(voices[1])
    assert "verfaellt_um" not in voices[1]
    win.lookup_action("sprache_verfaellt").change_state(GLib.Variant.new_boolean(True))
    heard(voices[1])
    heard(voices[2])
    assert voices[1]["verfaellt_um"] and voices[2]["verfaellt_um"] and win.expiry_timer
    picture(win, "sprache-7-verfaellt.png")
    keep = next(w for w in walk(win.bubbles) if isinstance(w, Gtk.Button) and "Behalten" in (w.get_label() or ""))
    keep.emit("clicked")
    settle(0.3)
    assert "verfaellt_um" not in voices[1] and voices[1]["behalten"]
    voices[2]["verfaellt_um"] = int(time.time()) - 1
    win.look_for_expired()
    settle(0.3)
    assert voices[2]["mid"] not in win.bubble_of and voices[1]["mid"] in win.bubble_of and not win.expiry_timer

    # a round video (f097): look, record, see it, send; it plays in its circle and the bar stops it
    win.make_round()
    maker = win.round_maker
    until(lambda: maker.picture.get_paintable() is not None, why="the camera's picture")
    assert not maker.camera.recording and "Mikrofon" in maker.line.get_label()
    maker.main.emit("clicked")
    assert maker.camera.recording and maker.state == "nimmt auf"
    settle(2.5)
    picture(win, "rund-1-aufnahme.png")
    maker.main.emit("clicked")
    assert maker.camera.pipeline is None, "camera off"
    until(lambda: maker.state == "fertig", seconds=60, why="made")
    settle(0.5)
    data, seconds, still = maker.made
    assert 1.8 < seconds < 3.5 and data[4:8] == b"ftyp" and still[:2] == b"\xff\xd8", seconds
    maker.see()
    settle(0.5)
    assert maker.media.get_playing()
    maker.see()
    picture(win, "rund-2-fertig.png")
    maker.main.emit("clicked")
    until(lambda: (last(max_).get("anhang") or {}).get("rund") and last(max_)["status"] == "gesendet", seconds=20, why="sent")
    settle(0.5)
    assert win.round_maker is None
    erika.fetch()
    came = last(erika)["anhang"]
    file = Path(SCRATCH) / "rund.mp4"
    file.write_bytes(erika.open_attachment(came))
    told = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(file)], capture_output=True, check=True).stdout)["streams"]
    assert came["rund"] is True and [(s["codec_name"], s.get("width"), s.get("height")) for s in told] == [("h264", 480, 480), ("aac", None, None)], told
    assert abs(float(told[0]["duration"]) - float(told[1]["duration"])) < 0.4, "picture and sound are as long as each other"
    circle = next(w for w in walk(win.bubble_of[last(max_)["mid"]]) if w.has_css_class("lichat-round"))
    assert (circle.get_width(), circle.get_height()) == (200, 200)
    circle.get_parent().emit("clicked")
    until(lambda: win.voice is not None and win.voice.get("texture") is not None and win.voice["media"].get_timestamp() > 200_000, why="it moves")
    assert win.bar.get_visible()
    picture(win, "rund-3-gespraech.png")
    win.close_voice()

    # the screen is locked: looking stops and goes on again, a recording ends and waits to be seen
    win.make_round()
    maker = win.round_maker
    until(lambda: maker.picture.get_paintable() is not None, why="the camera's picture")
    win.screen_is(True)
    assert maker.camera.pipeline is None and maker.state == "bereit"
    win.screen_is(False)
    until(lambda: maker.picture.get_paintable() is not None, why="and again")
    maker.main.emit("clicked")
    settle(1.6)
    win.screen_is(True)
    assert maker.camera.pipeline is None and maker.state == "arbeitet"
    until(lambda: maker.state == "fertig", seconds=60, why="made")
    win.screen_is(False)
    assert maker.made and maker.camera.pipeline is None
    maker.dialog.force_close()
    settle(0.3)

    # given up: camera off and nothing readable left
    win.make_round()
    win.round_maker.main.emit("clicked")
    settle(0.6)
    camera = win.round_maker.camera
    assert "Zu laut" not in win.round_maker.line.get_label()
    source(camera.pipeline).set_property("volume", 1.0)
    until(lambda: TOO_LOUD in win.round_maker.line.get_label(), 4, "kein Hinweis beim Video")
    picture(win, "rund-zu-laut.png")
    win.close()
    settle(0.3)
    assert camera.pipeline is None and win.round_maker is None, "no camera without a window"
    win.present()
    assert not [f for f in klartext.private().glob("*") if f.suffix in (".mkv", ".mp4", ".m4a")], list(klartext.private().glob("*"))
    rund.CAMERA = "v4l2src device=/dev/gibt-es-nicht"
    win.make_round()
    until(lambda: "Keine Kamera" in win.round_maker.line.get_label(), why="says so")
    assert not win.round_maker.main.get_sensitive()
    win.round_maker.dialog.force_close()
    print("ALLES OK", flush=True)
    os._exit(0)


if __name__ == "__main__":
    if "--shots" in sys.argv:
        test_gui_teilen.SHOTS = Path(sys.argv[sys.argv.index("--shots") + 1])
    main()
