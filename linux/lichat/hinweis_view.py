"""„Max sendet mit Tönen“ with „Zuhören“ (d013c546): whoever starts a coupling or Morse in a conversation of two lets the other side know,
end-to-end encrypted and without the text (hinweis.py). The microphone or camera opens only after a click there. The twin of Ansage.kt.

The sender waits up to WAIT_S for somebody to listen; „Jetzt senden“ skips that. Without a network it begins at once. Both at once:
hinweis.py says who goes first, the other one listens meanwhile and follows.
[HintUI] belongs to app.Window, the coupling itself is in app.talk_by_sound."""

import time

from gi.repository import Gio, GLib, Gtk

WAIT_S = 5
RENEW_S = 90
ANSWER_S = 15                   # what a confirmation takes
WAYS = {None: "ton", "licht": "licht", "morseton": "morseton", "morse": "morselicht"}          # talk_by_sound's names → the hint's; nothing else has one
OPENS = {hint: way for way, hint in WAYS.items()}
SAYS = {"ton": "sendet mit Tönen", "licht": "sendet mit Licht", "morseton": "morst mit Ton", "morselicht": "morst mit Licht"}


def by_light(way):
    return way in ("licht", "morselicht")


class HintUI:
    hint_going = None           # mine: {"cid", "way", "id", "talk", "go", "at", "started", "told", "seconds"}
    hint_timer = 0
    hint_answered = None        # the id „bereit“ was sent for
    hint_asking = False         # „bereit“ is on its way, or will be tried again in a moment
    hint_away = None            # the id that was put away with ×, only in this window
    sound_way, sound_open_now, sound_met = None, False, False

    # ---------------------------------------------------------------- the other side: somebody sounds

    def hint_card(self):
        from .app import LIGHT_SIGN, MORSE_SIGN
        self.hint_signs = {"ton": "lichat-akustik-symbolic", "licht": LIGHT_SIGN, "morseton": MORSE_SIGN, "morselicht": MORSE_SIGN}
        self.hint_bar = Gtk.Box(spacing=10, margin_start=16, margin_end=16, margin_top=4, margin_bottom=2, visible=False, css_classes=["lichat-sound-bar"])
        self.hint_sign = Gtk.Image(pixel_size=20, css_classes=["lichat-sound-sign"])
        self.hint_text = Gtk.Label(xalign=0, wrap=True, css_classes=["lichat-name"], accessible_role=Gtk.AccessibleRole.STATUS)
        self.hint_more = Gtk.Label(xalign=0, wrap=True, css_classes=["lichat-subtitle"])
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, hexpand=True)
        words.append(self.hint_text)
        words.append(self.hint_more)
        self.hint_listen = Gtk.Button(css_classes=["flat", "lichat-sound-sign"], valign=Gtk.Align.CENTER)
        self.hint_listen.connect("clicked", lambda *_: self.listen_to_hint())
        away = self.hint_close = Gtk.Button(icon_name="window-close-symbolic", css_classes=["flat", "circular"], valign=Gtk.Align.CENTER, tooltip_text="Ausblenden")
        away.update_property([Gtk.AccessibleProperty.LABEL], ["Ausblenden"])
        away.connect("clicked", lambda *_: self.put_hint_away())
        for part in (self.hint_sign, words, self.hint_listen, away):
            self.hint_bar.append(part)
        return self.hint_bar

    def hint_here(self):
        cid = self.current
        return self.account.hint_now(cid) if cid is not None and not self.composing and cid in self.account.chats and self.account.sound_on else None

    def show_hint(self):
        """The card as it is now; asked again when the hint runs out. With that coupling open here already: no card, only „bereit“."""
        if self.hint_timer:
            GLib.source_remove(self.hint_timer)
            self.hint_timer = 0
        hint = self.hint_here()
        busy = getattr(self, "sound_bar", None) is not None and (self.sound_way == (hint or {}).get("way") or getattr(self.sound_talk, "sending", None) or self.hint_going)
        self.hint_bar.set_visible(bool(hint) and not busy and hint["id"] != self.hint_away)
        if not hint:
            return
        self.hint_timer = GLib.timeout_add(int(max(hint["rest"], 0) * 1000) + 200, self.hint_over)
        self.answer_hint()
        light = by_light(hint["way"])
        self.hint_sign.set_from_icon_name(self.hint_signs[hint["way"]])
        self.hint_text.set_label(f"{self.account.display(hint['from'])} {SAYS[hint['way']]}")
        self.hint_more.set_label("Die Kamera geht erst mit „Zusehen“ an." if light else "Das Mikrofon geht erst mit „Zuhören“ an.")
        self.hint_listen.set_label("Zusehen" if light else "Zuhören")

    def put_hint_away(self):
        hint = self.hint_here()
        self.hint_away = hint and hint["id"]
        self.show_hint()
        self.input_again()

    def hint_over(self):
        self.hint_timer = 0
        self.show_hint()
        return False

    def listen_to_hint(self):
        hint = self.hint_here()
        if hint:
            self.talk_by_sound(way=OPENS[hint["way"]])          # „bereit“ goes once microphone or camera really give something (ear_open)
        self.show_hint()

    def ear_open(self, talk):
        """The first sound or picture has come in, also the first one after something of my own."""
        if self.sound_open_now or getattr(self, "sound_bar", None) is None or self.sound_talk is not talk or talk.sending:
            return
        self.sound_open_now = True
        self.answer_hint()

    def answer_hint(self):
        """„Bereit“ – never while something of mine sounds; while mine only goes first the core refuses, and it is tried again."""
        hint = self.hint_here()
        if not hint or self.hint_asking or hint["id"] == self.hint_answered or not self.sound_open_now or getattr(self, "sound_bar", None) is None \
                or self.sound_way != hint["way"] or self.sound_talk.cid != self.current or self.sound_talk.sending:
            return
        self.hint_asking = True
        account, cid = self.account, self.current

        def again():
            self.hint_asking = False
            if self.account is account:
                self.answer_hint()
            return False

        def told(done, _error):
            if done:
                self.hint_answered = hint["id"]
            GLib.timeout_add(0 if done else 300, again)
        self.hint_job(lambda: account.hint_ready(cid, hint["id"]), told)

    def hint_job(self, job, done=None):
        """On its own thread: neither a text nor a photo on its way holds it up."""
        from .app import Worker
        Worker.wait(job, done)

    def hint_news(self, news):
        for item in news:
            what, cid = item.get("hint"), item.get("chat")
            if not what:
                continue
            if what == "bereit":
                self.hint_is_heard()
                continue
            now = self.account.hint_now(cid)
            if what == "beginn" and now and now["id"] == item["id"] and item.get("melden") and self.account.sound_on \
                    and not (self.is_active() and self.get_visible() and cid == self.current):
                self.notify_hint(cid, now)
            elif not now:
                self.get_application().withdraw_notification(f"lichat-ton-{cid}")
            if cid == self.current:
                self.show_hint()

    def notify_hint(self, cid, hint):
        note = Gio.Notification.new("LiChat")
        note.set_body(f"{self.account.display(hint['from'])} {SAYS[hint['way']]}" if self.settings["vorschau"] else "Jemand möchte dir etwas ohne Netz senden")
        note.set_default_action_and_target("app.oeffnen", GLib.Variant.new_string(cid))
        self.last_notification = note
        app = self.get_application()
        app.send_notification(f"lichat-ton-{cid}", note)

        def over():
            now = self.account.hint_now(cid) if self.account is not None else None
            if now:                             # renewed meanwhile
                GLib.timeout_add(int(now["rest"] * 1000) + 500, over)
            else:
                app.withdraw_notification(f"lichat-ton-{cid}")
            return False
        GLib.timeout_add(int(hint["rest"] * 1000) + 500, over)

    # ---------------------------------------------------------------- this side: I am about to sound

    def hint_line(self):
        """Under the state in the coupling's bar: who has been told, who listens, „Jetzt senden“."""
        line = Gtk.Box(spacing=10, visible=False)
        self.hint_says = Gtk.Label(xalign=0, wrap=True, hexpand=True, accessible_role=Gtk.AccessibleRole.STATUS)
        self.hint_now_button = Gtk.Button(label="Jetzt senden", css_classes=["flat", "lichat-sound-sign"], valign=Gtk.Align.CENTER)
        self.hint_now_button.connect("clicked", lambda *_: self.hint_go())
        line.append(self.hint_says)
        line.append(self.hint_now_button)
        self.hint_mine = line
        return line

    def tell_first(self, seconds, go):
        """[go] sounds – at once, or when somebody listens, after WAIT_S at the latest."""
        talk = self.sound_talk
        account, cid, way = self.account, talk.cid, self.sound_way
        known = self.sound_met or getattr(talk, "partner", None) is not None
        if way is None or self.offline or not account.coupling_hints or len(account.members(cid)) != 2 or known and not account.hint_taken(cid, way):
            self.sound_open_now = False
            go()
            return
        going = self.hint_going = {"cid": cid, "way": way, "id": None, "talk": talk, "go": go, "at": time.monotonic(), "started": False,
                                   "told": 0, "before": None, "seconds": max(30, round(WAIT_S + seconds + ANSWER_S)), "account": account, "over": False}
        self.sound_send.set_sensitive(False)
        self.hint_says_wait(going)
        self.hint_now_button.set_visible(True)
        self.hint_mine.set_visible(True)
        GLib.timeout_add(250, self.hint_tick, going)

        def begun(number, _error):
            if number is None:
                if self.hint_going is going and not going["started"]:
                    self.hint_go()
                return
            going["id"], going["told"] = number, time.monotonic()
            if going["started"]:                 # „Jetzt senden“ was quicker than that
                account.hint_begun(cid)
            if going["over"]:                    # it was over sooner than the server answered
                self.hint_job(lambda: account.hint_end(cid, number))
            else:
                self.hint_is_heard()
        self.hint_job(lambda: account.hint_begin(cid, way, going["seconds"]), begun)

    def hint_says_wait(self, going):
        title = going["account"].title(going["cid"])
        self.hint_says.set_label(f"{going['account'].display(going['before'])} sendet gerade. Danach bist du dran." if going["before"]
                                 else f"Wartet, bis {title} {'zusieht' if by_light(going['way']) else 'zuhört'} …")

    def hint_in_turn(self, going, now):
        """Whether it is mine to begin. While the other side goes first the five seconds do not run; afterwards they start anew."""
        before = going["account"].hint_waits(going["cid"]) if going["id"] else None
        if before != going["before"]:
            going["before"] = before
            self.hint_says_wait(going)
            if before is None:
                going["told"] = 0                 # say so again, with the whole time still to come
        if before:
            going["at"] = now
        return before is None

    def hint_tick(self, going):
        if self.hint_going is not going:
            return False
        now = time.monotonic()
        if not going["started"]:
            if self.hint_in_turn(going, now) and now - going["at"] >= WAIT_S:
                self.hint_go()
        elif going["talk"].sending is None:
            self.end_hint()
            return False
        if self.hint_going is going and going["id"] and now - going["told"] > min(RENEW_S, going["seconds"] - 10):
            going["told"], account, cid, number = now, going["account"], going["cid"], going["id"]
            self.hint_job(lambda: account.hint_renew(cid, number, going["seconds"]))
        return self.hint_going is going

    def hint_go(self):
        going = self.hint_going
        if going is None or going["started"]:
            return
        going["started"] = True
        going["account"].hint_begun(going["cid"])
        self.sound_open_now = False              # it hears again after this, ear_open
        self.hint_now_button.set_visible(False)
        self.hint_mine.set_visible(bool(going.get("heard")))
        self.sound_send.set_sensitive(True)
        going["go"]()
        if self.hint_going is going and going["talk"].sending is None:           # it could not begin, the bar says why
            self.end_hint()

    def hint_is_heard(self):
        going = self.hint_going
        name = going["account"].hint_heard(going["cid"], going["id"]) if going and going["id"] else None
        if not name or going.get("heard"):
            return
        going["heard"] = True
        self.hint_says.set_label(f"{self.account.display(name)} {'sieht' if by_light(going['way']) else 'hört'} zu")
        self.hint_now_button.set_visible(False)
        self.hint_mine.set_visible(True)
        self.hint_go()

    def end_hint(self):
        """Sent, stopped or left: the card over there goes."""
        going, self.hint_going = self.hint_going, None
        if going is None:
            return
        going["over"] = True
        self.hint_mine.set_visible(False)
        if not going["started"]:
            self.sound_send.set_sensitive(True)
        if going["id"]:
            account, cid, number = going["account"], going["cid"], going["id"]
            self.hint_job(lambda: account.hint_end(cid, number))
