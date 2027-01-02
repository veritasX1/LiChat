"""Voice messages in the window (864041bf, f0-12, ba78f4f4): recording one, its bubble, and what plays – with the bar that stops it from
every conversation. The microphone is in recorder.py, the sound in player.py."""

import math
import os
import time
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402

from . import klartext, textur  # noqa: E402
from .account import CALLS, unb64  # noqa: E402
from .notizen import NOTES  # noqa: E402
from .player import NO_SOUND, Player  # noqa: E402
from .recorder import TOO_LOUD, Recorder  # noqa: E402
from .photo_view import in_size  # noqa: E402
from .sticker_view import wait  # noqa: E402


class VoiceUI:
    """Mixed into app.Window – uses its account, uploader, input line and transcript."""

    # ------------------------------------------------------------------------------------------ voice messages (864041bf)
    # Like Messages: ▶ ⇄ ⏸, the wave fills as it plays, the time left counts down, a pause keeps the place, a click or drag
    # on the wave jumps, at the end it is back at the start. Played here (player.py), not in another app.

    WAVE = (6, 12, 18, 10, 16, 8, 14, 20, 12, 6, 10, 16, 8, 12)

    # f0-12 – recording like Messages on the Mac: the microphone runs with a red dot and the time; ■ ends it and the
    # recording can be heard first (▶), ✕ throws it away, ↑ sends it (also straight from recording).

    def show_mic(self):
        recording = getattr(self, "recorded", None) is not None or self.recorder_running()
        self.mic.set_visible(self.mic_hold is not None or getattr(self, "sound_bar", None) is None and not recording and not self.input.get_text() and not getattr(self, "staged", None) and not self.composing and self.current not in (None, CALLS) and not self.fedi_here())
        self.send_button.set_visible(self.mic_hold is None and getattr(self, "sound_bar", None) is None and not recording
                                     and bool(self.input.get_text().strip() or getattr(self, "staged", None)) and (self.composing or self.current not in (None, CALLS)))
        self.input.set_visible(not recording)
        self.record_box.set_visible(recording)

    def recorder_running(self):
        return getattr(self, "recorder", None) is not None and self.recorder.running

    def recording_line(self):
        box = Gtk.Box(spacing=8, hexpand=True, visible=False, css_classes=["lichat-recording"])
        drop = Gtk.Button(icon_name="window-close-symbolic", css_classes=["flat", "circular"], tooltip_text="Aufnahme verwerfen")
        drop.update_property([Gtk.AccessibleProperty.LABEL], ["Aufnahme verwerfen"])
        drop.connect("clicked", lambda *_: self.end_recording(send=False))
        self.record_dot = Gtk.Label(label="●", css_classes=["lichat-record-dot"])
        self.record_label = Gtk.Label(xalign=0, hexpand=True)
        self.record_pause = Gtk.Button(css_classes=["flat", "circular"])
        self.record_pause.connect("clicked", lambda *_: self.pause_recording())
        self.record_play = Gtk.Button(css_classes=["flat", "circular"])
        self.record_play.connect("clicked", lambda *_: self.recording_pressed())
        send = Gtk.Button(label="↑", css_classes=["circular", "lichat-send"], tooltip_text="Sprachnachricht senden",
                          valign=Gtk.Align.CENTER, halign=Gtk.Align.CENTER)
        send.update_property([Gtk.AccessibleProperty.LABEL], ["Sprachnachricht senden"])
        send.connect("clicked", lambda *_: self.end_recording(send=True))
        self.record_drop, self.record_send = drop, send
        self.record_once = Gtk.ToggleButton(label="①", css_classes=["flat", "circular", "lichat-record-once"], valign=Gtk.Align.CENTER, tooltip_text="Einmal anhören, danach ist sie weg")
        self.record_once.update_property([Gtk.AccessibleProperty.LABEL], ["Einmal anhören"])
        for child in (drop, self.record_dot, self.record_label, self.record_once, self.record_pause, self.record_play, send):
            box.append(child)
        self.record_box = box
        return box

    def record(self):
        if self.current is None or self.recorder_running() or self.phone_holds_mic():
            return
        if getattr(self, "recorder", None) is None:
            self.recorder = Recorder()
        self.recorded, self.said_loud = None, False
        self.record_once.set_active(False)
        self.record_once.set_visible(self.current != NOTES)
        self.pause_voice()                    # it would be in the recording
        if not self.recorder.start():
            self.show_notice("Kein Mikrofon gefunden – ist eines angeschlossen und freigegeben?")
            return
        self.recording_for = self.current
        self.record_dot.set_visible(True)
        self.show_paused()
        self.record_play.set_icon_name("media-playback-stop-symbolic")
        self.say_play("Aufnahme beenden und anhören")
        self.show_mic()
        self.record_tick()
        GLib.timeout_add(250, self.record_tick)

    def record_tick(self):
        if not self.recorder_running():
            return False
        if self.recorder.overload.found and not self.said_loud:
            self.said_loud = True                 # once for each recording
            self.show_notice(TOO_LOUD)
        seconds = int(self.recorder.seconds)
        what = "Pausiert" if self.recorder.paused else "Aufnahme"
        if self.mic_hold is not None:
            what = "Loslassen zum Verwerfen" if self.mic_hold else "Loslassen zum Anhören · nach links zum Verwerfen"
        self.record_says(f"{what}  {seconds // 60}:{seconds % 60:02d}")
        return True

    def record_says(self, words=None):
        """[words] None: the same as before. With another conversation open it says whom the recording is for."""
        self.record_words = words = words or getattr(self, "record_words", "")
        cid = getattr(self, "recording_for", None)
        self.record_label.set_label(words if cid == self.current or cid not in self.account.chats else f"{words}, für {self.account.title(cid)}")

    def say_play(self, what):
        """The button's hint, also for a screen reader – it is ■, ▶ and ⏸ in turn."""
        self.record_play.set_tooltip_text(what)
        self.record_play.update_property([Gtk.AccessibleProperty.LABEL], [what])

    def show_paused(self):
        paused = self.recorder.paused
        self.record_pause.set_visible(self.recorder_running() and self.mic_hold is None)
        self.record_pause.set_icon_name("media-record-symbolic" if paused else "media-playback-pause-symbolic")
        said = "Weiter aufnehmen" if paused else "Aufnahme pausieren"
        self.record_pause.set_tooltip_text(said)
        self.record_pause.update_property([Gtk.AccessibleProperty.LABEL], [said])
        self.record_dot.set_opacity(0.3 if paused else 1)
        for button in (self.record_drop, self.record_once, self.record_play, self.record_send):
            button.set_visible(self.mic_hold is None)            # held: letting go decides

    def pause_recording(self):
        """⏸ and ● (f086): the microphone rests, and what follows joins on without a gap."""
        if self.recorder_running():
            self.recorder.resume() if self.recorder.paused else self.recorder.pause()
            self.show_paused()
            self.record_tick()

    # f084 – the microphone held: it records while the finger or the button is down. Letting go ends it, to be heard first and then
    # sent, like Messages; pulled to the left it is thrown away. mic_hold: None not held, else whether letting go throws away.

    HOLD_MS, HOLD_AWAY = 350, 80
    mic_hold = None

    def mic_held(self):
        drag = Gtk.GestureDrag(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        waiting = [0]

        def held():
            waiting[0] = 0
            self.mic_hold = False
            self.record()
            if not self.recorder_running():
                self.mic_hold = None
                self.show_mic()
                return False
            drag.set_state(Gtk.EventSequenceState.CLAIMED)          # no click any more
            return False

        def moved(_g, dx, _dy):
            if self.mic_hold is not None and self.mic_hold != (dx < -self.HOLD_AWAY):
                self.mic_hold = not self.mic_hold
                self.record_tick()

        def over(*_):
            if waiting[0]:
                GLib.source_remove(waiting[0])
                waiting[0] = 0
            if self.mic_hold is None:
                return
            away, self.mic_hold = self.mic_hold, None
            if away:
                self.end_recording(send=False)
            else:
                self.recording_pressed()
            self.show_paused()

        def begun(*_):
            waiting[0] = GLib.timeout_add(self.HOLD_MS, held)
        drag.connect("drag-begin", begun)
        drag.connect("drag-update", moved)
        drag.connect("end", over)                                    # also when the system takes it away: what was said is kept
        self.mic.add_controller(drag)
        self.mic_drag = drag

    def recording_pressed(self):
        """■ while recording: stop and keep it for listening; ▶/⏸ afterwards: hear it first."""
        if self.recorder_running():
            self.recorded = self.recorder.stop(keep=True)
            if self.recorded is None:
                self.show_notice("Die Aufnahme war zu kurz.")
                self.show_mic()
                return
            data, seconds, _bars = self.recorded
            fd, name = klartext.file(".m4a", len(data))
            with os.fdopen(fd, "wb") as f:
                f.write(data)
            self.record_preview_path = Path(name)
            media = self.record_preview = Player(name, on_ended=lambda: (media.set_playing(False), media.seek(0), self.say_play("Anhören"), self.record_play.set_icon_name("media-playback-start-symbolic")))
            self.record_dot.set_visible(False)
            self.show_paused()
            self.record_says(f"Sprachnachricht  {int(seconds) // 60}:{int(round(seconds)) % 60:02d}")
            self.record_play.set_icon_name("media-playback-start-symbolic")
            self.say_play("Anhören")
            self.show_mic()
            return
        media = getattr(self, "record_preview", None)
        if media is not None:
            if media.get_error():
                self.show_notice(NO_SOUND)
                return
            media.set_playing(not media.get_playing())
            self.say_play("Anhalten" if media.get_playing() else "Anhören")
            self.record_play.set_icon_name("media-playback-pause-symbolic" if media.get_playing() else "media-playback-start-symbolic")

    def end_recording(self, send):
        if self.recorder_running():
            self.recorded = self.recorder.stop(keep=send)
        recorded, self.recorded = getattr(self, "recorded", None), None
        media = getattr(self, "record_preview", None)
        if media is not None:
            media.close()
            self.record_preview = None
            self.record_preview_path.unlink(missing_ok=True)
        cid = getattr(self, "recording_for", None)
        self.show_mic()
        self.input.grab_focus()
        if not send or recorded is None or cid is None:
            if send:
                self.show_notice("Die Aufnahme war zu kurz.")
            return
        data, seconds, bars = recorded
        account, once = self.account, self.record_once.get_active()
        answer = self.take_reply(cid)

        def keep():
            return account.send_attachment(cid, data, "Sprachnachricht.m4a", "audio/mp4", "sprache", duration=seconds, wave=bars, once=once,
                                           changed=self.upload_moved, defer=True, **answer)

        def done(_cid, error):
            self.show_notice(error)
            self.fill_list()
            self.show_conversation()

        self.keep_and_send(cid, keep, done, attachment=True)

    def voice_bubble(self, info, mine, box, message=None):
        bubble = Gtk.Box(spacing=8, css_classes=["lichat-bubble", "lichat-mine" if mine else "lichat-theirs", "lichat-voice"])
        toggle = Gtk.Button(css_classes=["flat", "lichat-voice-button"], tooltip_text="Abspielen")
        # the message's real wave when it brought one (1a682a79, like Signal), else the fixed one
        bars = [max(1, min(31, int(v))) for v in info.get("welle") or []] or [h * 31 // 20 for h in self.WAVE]
        wave = Gtk.DrawingArea(content_width=200, content_height=26, valign=Gtk.Align.CENTER)
        time_label = Gtk.Label(css_classes=["lichat-voice-time"])
        bubble.append(toggle)
        bubble.append(wave)
        bubble.append(time_label)
        unheard = message is not None and not mine and not message.get("angehoert")
        if unheard:
            # never heard: a dot beside the time, like Signal
            bubble.append(Gtk.Label(label="●", css_classes=["lichat-unheard"], tooltip_text="Noch nicht angehört"))
            dot = bubble.get_last_child().weak_ref()
        key = info.get("id")

        def state():
            voice = getattr(self, "voice", None)
            if not voice or voice["id"] != key:
                return None, 0.0, int(round(info.get("dauer") or 0))
            media = voice["media"]
            length = media.get_duration() or 1
            return media, media.get_timestamp() / length, max(0, (length - media.get_timestamp() + 999_999) // 1_000_000)

        # the button holds pressed() and the wave its gestures – neither may hold them back, or the bubble never goes
        weak = [w.weak_ref() for w in (toggle, time_label, wave)]

        def refresh():
            toggle, time_label, wave = (w() for w in weak)
            if toggle is None or time_label is None or wave is None:
                return False
            media, fraction, left = state()
            playing = media is not None and media.get_playing()
            toggle.set_label("⏸" if playing else "▶")
            toggle.set_tooltip_text("Anhalten" if playing else "Abspielen")
            time_label.set_label(f"{left // 60}:{left % 60:02d}")
            wave.queue_draw()
            if unheard and message.get("angehoert") and dot() is not None:
                dot().set_visible(False)
            return True

        def draw(_area, cr, width, height):
            media, fraction, _left = state()
            step = width / len(bars)
            for i, h in enumerate(bars):
                done = media is not None and (i + 0.5) / len(bars) <= fraction
                alpha = 0.8 if media is None else (1.0 if done else 0.4)
                cr.set_source_rgba(*((1, 1, 1) if self.light_text(mine) else (0.11, 0.11, 0.12)), alpha)
                tall = max(2.0, height * h / 31)
                cr.rectangle(i * step + step * 0.2, (height - tall) / 2, max(1.5, step * 0.6), tall)
                cr.fill()
        wave.set_draw_func(draw)

        def jump(x):
            media, _f, _l = state()
            wave = weak[2]()
            if wave is not None and media is not None and media.get_duration():
                media.seek(int(media.get_duration() * max(0.0, min(1.0, x / max(1, wave.get_width())))))
                refresh()
        click = Gtk.GestureClick()
        click.connect("pressed", lambda _g, _n, x, _y: jump(x))
        drag = Gtk.GestureDrag()
        drag.connect("drag-update", lambda g, dx, _dy: jump(g.get_start_point()[1] + dx))
        wave.add_controller(click)
        wave.add_controller(drag)

        cid, mid = self.current, (message or {}).get("mid")
        toggle.connect("clicked", lambda *_: self.play_voice(cid, mid, info))
        refresh()
        if len(self.voice_looks) > 300:
            self.voice_looks = {k: look for k, look in self.voice_looks.items() if look()}
        self.voice_looks[key] = refresh
        bubble.update_property([Gtk.AccessibleProperty.LABEL], [f"Sprachnachricht, {int(round(info.get('dauer') or 0))} Sekunden"])
        box.append(bubble)
        return box

    # ------------------------------------------------------------------------------------------ what plays (f089, f091, f092)

    RATES = (1.0, 1.5, 2.0)
    voice = None              # {"id", "media", "cid", "mid", "from", "path"} – one at a time, in whatever conversation
    voice_rate = 1.0          # kept for the next one, like on Android
    voice_wanted = None       # the one being fetched: a second click elsewhere counts, not whichever is loaded last
    voice_timer = expiry_timer = 0
    ROUND = 200

    def voice_bar(self):
        """While something plays or rests midway: at the top of every conversation – ⏸, whose it is (a click goes there), the time
        left, the speed, ✕. It lies over the messages, so nothing below moves."""
        self.voice_looks = {}
        bar = Gtk.Box(spacing=6, css_classes=["lichat-voice-bar"], halign=Gtk.Align.CENTER, valign=Gtk.Align.START, margin_top=8, visible=False)
        self.bar_toggle = Gtk.Button(css_classes=["flat", "circular"])
        self.bar_toggle.connect("clicked", lambda *_: self.toggle_voice())
        self.bar_name = Gtk.Label(ellipsize=Pango.EllipsizeMode.END, max_width_chars=24)
        there = Gtk.Button(child=self.bar_name, css_classes=["flat"], tooltip_text="Zum Gespräch")
        there.connect("clicked", lambda *_: self.voice and self.open_chat(self.voice["cid"]))
        self.bar_time = Gtk.Label(css_classes=["lichat-voice-time"])
        self.bar_rate = Gtk.Button(css_classes=["flat", "lichat-voice-rate"], tooltip_text="Geschwindigkeit")
        self.bar_rate.connect("clicked", lambda *_: self.next_rate())
        close = Gtk.Button(icon_name="window-close-symbolic", css_classes=["flat", "circular"], tooltip_text="Beenden")
        close.update_property([Gtk.AccessibleProperty.LABEL], ["Sprachnachricht beenden"])
        close.connect("clicked", lambda *_: self.close_voice())
        for child in (self.bar_toggle, there, self.bar_time, self.bar_rate, close):
            bar.append(child)
        self.bar = bar
        return bar

    def once_voice_bubble(self, message, mine, box):
        """To be heard once (f095): only what it is and where it stands. The sender cannot hear it either."""
        info, cid, mid, state = message["anhang"], self.current, message.get("mid"), self.account.once_state(message)
        seconds = int(round(info.get("dauer") or 0))
        label = Gtk.Label(xalign=0, css_classes=["lichat-bubble", "lichat-mine" if mine else "lichat-theirs"])
        button = Gtk.Button(child=label, css_classes=["lichat-attachment", "flat"])
        weak = [button.weak_ref(), label.weak_ref()]

        def look():
            button, label = (w() for w in weak)
            if button is None or label is None:
                return False
            voice = self.voice if self.voice is not None and self.voice["id"] == info["id"] else None
            now = self.account.once_state(message)
            if voice is not None:
                note = "Anhalten" if voice["media"].get_playing() else "Weiter anhören"
            elif state == "eigen":
                note = "Angehört" if message.get("geoeffnet_von") else "Einmal anhören"
            else:
                note = {"neu": "Einmal anhören", "geoeffnet": "Angehört", "abgelaufen": "Abgelaufen"}[now]
            text = f"①  Sprachnachricht  {seconds // 60}:{seconds % 60:02d}\n{note}"
            if label.get_label() != text:
                label.set_label(text)
            button.can_play = voice is not None or now == "neu"
            button.set_can_target(button.can_play)            # not greyed out: it is still to be read
            return True
        button.connect("clicked", lambda b: b.can_play and self.play_voice(cid, mid, info))
        look()
        self.voice_looks[info["id"]] = look
        box.append(button)
        return self.with_upload(box, message)

    def round_bubble(self, message, mine, box):
        """A round video message (f097): plays in its circle, with sound; the bar on top stops it from everywhere."""
        info, cid, mid, size = message["anhang"], self.current, message.get("mid"), self.ROUND
        still = None
        try:
            still = textur.texture(unb64(info["vorschau"]))
        except (KeyError, ValueError, GLib.Error):
            pass
        picture = Gtk.Picture(paintable=still, can_shrink=True, content_fit=Gtk.ContentFit.COVER)
        frame = Gtk.Overlay(child=in_size(picture, size, size), css_classes=["lichat-round"], overflow=Gtk.Overflow.HIDDEN)
        sign = Gtk.Label(label="▶", css_classes=["lichat-play"], halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        seconds = int(round(info.get("dauer") or 0))
        time_label = Gtk.Label(label=f"{seconds // 60}:{seconds % 60:02d}", css_classes=["lichat-round-time"], halign=Gtk.Align.CENTER, valign=Gtk.Align.END, margin_bottom=10)
        frame.add_overlay(sign)
        frame.add_overlay(time_label)
        button = Gtk.Button(child=frame, css_classes=["lichat-attachment", "flat"], halign=Gtk.Align.END if mine else Gtk.Align.START)
        button.update_property([Gtk.AccessibleProperty.LABEL], [f"Videonachricht, {seconds} Sekunden"])
        weak = [w.weak_ref() for w in (picture, sign, time_label)]

        def look():
            picture, sign, time_label = (w() for w in weak)
            if picture is None or sign is None or time_label is None:
                return False
            voice = self.voice if self.voice is not None and self.voice["id"] == info["id"] else None
            sign.set_visible(voice is None or not voice["media"].get_playing())
            left = seconds if voice is None else math.ceil(max(0, voice["media"].get_duration() - voice["media"].get_timestamp()) / 1_000_000)
            time_label.set_label(f"{left // 60}:{left % 60:02d}")
            shown = voice.get("texture") if voice is not None else None
            if picture.get_paintable() is not (shown or still):
                picture.set_paintable(shown or still)
            return True
        button.connect("clicked", lambda *_: self.play_voice(cid, mid, info))
        look()
        self.voice_looks[info["id"]] = look
        box.append(button)
        return self.with_upload(box, message)

    def expiry_line(self, message, mine):
        """Under a voice message that goes two minutes after hearing (f096): says so, and „Behalten“, like Messages."""
        cid, mid = self.current, message["mid"]

        def keep(*_):
            self.account.keep_voice(cid, mid)
            self.show_conversation()
        button = Gtk.Button(label="Wird gleich gelöscht · Behalten", css_classes=["flat", "lichat-edited"], halign=Gtk.Align.START, tooltip_text="Zwei Minuten nach dem Anhören")
        button.connect("clicked", keep)
        return button

    def look_for_expired(self):
        """What is due goes now, and the next look is when the next one is due – no clock runs while nothing is."""
        account = self.account
        gone = account.voices_over(playing=self.voice["mid"] if self.voice is not None else None)
        if gone:
            self.fill_list()
            if self.current in gone:
                self.show_conversation()
        self.vanish_soon()                       # f145: they have a time of their own
        self.expiry_clock()
        return False

    def expiry_clock(self):
        if self.expiry_timer:
            GLib.source_remove(self.expiry_timer)
            self.expiry_timer = 0
        account = self.account
        self.vanish_lines()
        voices = account.voice_expires
        due = [at for chat in list(account.chats.values()) for m in list(chat["messages"]) for at in (m.get("verfaellt_um") if voices else None, m.get("weg_um")) if at]
        if due:
            def look():
                self.expiry_timer = 0
                self.look_for_expired()
                return False
            self.expiry_timer = GLib.timeout_add(int(max(1.0, min(60.0, min(due) - time.time() + 0.2)) * 1000), look)
        return False

    def on_expiry_setting(self, action, value):
        action.set_state(value)
        self.account.set_voice_expires(value.get_boolean())
        self.look_for_expired()
        self.show_conversation()

    def play_voice(self, cid, mid, info):
        """▶ or ⏸ in a bubble; another one takes over from what is playing."""
        key = info.get("id")
        if self.voice is not None and self.voice["id"] == key:
            self.toggle_voice()
            return
        self.pause_voice()
        self.voice_wanted = key
        account, folder = self.account, self.private_folder()
        message = account.find_message(cid, mid) if cid and mid else None
        once = bool(info.get("einmal"))

        def job():
            if not once and message is not None and message.get("from") != account.username:
                account.mark_listened(cid, key)      # the dot goes (1a682a79)
            path = folder / f"{key[:8]}-sprache.m4a"
            data = account.fetch_once(cid, mid) if once else account.open_attachment(info)
            with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as f:
                f.write(data)
            return path

        def loaded(path, error):
            self.show_notice(error)
            if path is None or self.voice_wanted != key or not self.get_visible():
                if path is not None:
                    path.unlink(missing_ok=True)
                return
            self.voice_wanted = None
            self.close_voice()
            klartext.shown[path] = key               # deleted while it pauses: the file goes at once
            voice = {"id": key, "cid": cid, "mid": mid, "from": (message or {}).get("from"), "path": path}

            def shown(texture):
                voice["texture"] = texture
                look = self.voice_looks.get(key)
                if look is not None:
                    look()
            media = Player(path, on_picture=shown if info.get("rund") else None, on_ended=lambda: GLib.idle_add(self.voice_over, key),
                           on_refused=lambda words: (self.show_notice(words), GLib.idle_add(
                               lambda: self.voice is not None and self.voice["id"] == key and self.close_voice())))
            if media.get_error():
                media.close()
                path.unlink(missing_ok=True)
                self.show_notice(NO_SOUND)
                return
            if once:            # opened means it begins to play; what could not be loaded or played does not count
                if not account.mark_opened(cid, mid):
                    media.close()
                    path.unlink(missing_ok=True)
                    self.show_conversation()
                    return
                self.worker.do(lambda: account.once_opened(cid, mid))
            self.voice = {**voice, "media": media}
            voice = self.voice
            media.set_rate(self.voice_rate)
            media.play()
            self.voice_moves()
        wait(job, loaded)          # a download holds up neither texts nor uploads

    def toggle_voice(self):
        if self.voice is not None:
            media = self.voice["media"]
            if media.get_error():
                self.show_notice(NO_SOUND)
                self.close_voice()
                return
            media.set_playing(not media.get_playing())
            self.voice_moves()

    def pause_voice(self):
        self.voice_wanted = None
        if self.voice is not None and self.voice["media"].get_playing():
            self.voice["media"].set_playing(False)
            self.show_voice()

    def close_voice(self):
        old, self.voice = self.voice, None
        if old is not None:
            old["media"].close()
            old["path"].unlink(missing_ok=True)
            self.show_voice(old["id"])

    def next_rate(self):
        self.voice_rate = self.RATES[(self.RATES.index(self.voice_rate) + 1) % len(self.RATES)]
        if self.voice is not None:
            self.voice["media"].set_rate(self.voice_rate)
        self.show_voice()

    def voice_moves(self):
        self.show_voice()
        if not self.voice_timer:
            self.voice_timer = GLib.timeout_add(100, self.voice_tick)

    def voice_tick(self):
        if self.voice is not None and self.voice["cid"] and self.voice["mid"]:
            message = self.account.find_message(self.voice["cid"], self.voice["mid"]) if self.voice["cid"] in self.account.chats else None
            if message is None or message.get("zurueckgerufen") or message.get("geloescht"):
                self.close_voice()              # taken back or deleted: it falls silent as well
        self.show_voice()
        if self.voice is None or not self.voice["media"].get_playing():
            self.voice_timer = 0
            return False
        return True

    def show_voice(self, key=None):
        """The bubble it hangs on and the bar, as they are now."""
        voice = self.voice
        look = self.voice_looks.get(key or (voice or {}).get("id"))
        if look is not None:
            look()
        self.bar.set_visible(voice is not None)
        self.first_pill.set_margin_top(56 if voice is not None else 10)
        if voice is None:
            return
        media, account = voice["media"], self.account
        playing = media.get_playing()
        left = max(0, (media.get_duration() - media.get_timestamp()) / 1_000_000)
        said = "Anhalten" if playing else "Abspielen"
        if self.bar_toggle.get_tooltip_text() != said:
            self.bar_toggle.set_icon_name("media-playback-pause-symbolic" if playing else "media-playback-start-symbolic")
            self.bar_toggle.set_tooltip_text(said)
            self.bar_toggle.update_property([Gtk.AccessibleProperty.LABEL], [said])
        self.bar_name.set_label("Du" if voice["from"] == account.username else account.display(voice["from"]) if voice["from"] else "Sprachnachricht")
        self.bar_time.set_label(f"{math.ceil(left) // 60}:{math.ceil(left) % 60:02d}")
        self.bar_rate.set_label(f"{self.voice_rate:g}×".replace(".", ","))

    def voice_over(self, key):
        """At the end: the next one this person sent that I have not heard yet, in the same conversation; none – silence."""
        voice = self.voice
        if voice is None or voice["id"] != key:
            return False
        if self.account.heard_out(voice["cid"], voice["mid"]):
            self.show_conversation()
        self.close_voice()
        self.look_for_expired()
        following = self.voice_after(voice["cid"], voice["mid"])
        if following is not None:
            self.play_voice(voice["cid"], following["mid"], following["anhang"])
        return False

    def voice_after(self, cid, mid):
        messages = (self.account.chats.get(cid) or {}).get("messages", [])
        at = next((n for n, m in enumerate(messages) if mid and m.get("mid") == mid), None)
        if at is None or messages[at].get("from") == self.account.username:
            return None
        return next((m for m in messages[at + 1:] if m.get("from") == messages[at]["from"] and (m.get("anhang") or {}).get("art") == "sprache"
                     and not m["anhang"].get("einmal") and not any(m.get(k) for k in ("angehoert", "geloescht", "zurueckgerufen"))), None)
