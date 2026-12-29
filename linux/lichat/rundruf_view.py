"""„Rundruf“ in the window (a3c94ea7): „Zuhören“ opens the bar, then every way is heard at once; a mixin of app.Window. What happens is in
rundruf.py. While the bar is there it stands in for that of a coupling (sound_bar, sound_talk), so everything that ends one ends this, too."""

from gi.repository import Gtk

from .account import CALLS

SIGN = "lichat-akustik-symbolic"
WARNING = "Alle, die ihn empfangen, können mitlesen, über Meshtastic auch kilometerweit. Niemand kann sicher sagen, wer ruft."
MARKS = {"ton": "Rundruf mit Tönen", "funk": "Rundruf per Bluetooth", "mesh": "Rundruf über Meshtastic", "alle": "Rundruf auf allen Wegen"}
HOW = "Klicke auf „Zuhören“. Dann hört LiChat auf Töne, Morsezeichen und Bluetooth zugleich, und du kannst selbst rufen."


class CallUI:
    calls_known = None          # numbers of the calls read by Bluetooth since LiChat was started

    def call_offer(self):
        """„Zuhören“ above the input, as long as nobody listens."""
        self.call_button = Gtk.Button(label="Zuhören", halign=Gtk.Align.CENTER, margin_top=4, visible=False, css_classes=["flat", "lichat-sound-sign"])
        self.call_button.connect("clicked", lambda *_: self.listen_to_all())
        return self.call_button

    def show_call_offer(self):
        self.call_button.set_visible(self.current == CALLS and not self.composing and getattr(self, "sound_bar", None) is None)

    def call_carriers(self, level, on):
        """The ways of this computer, [on]: those the person switched on (930e680d); what turns out to be missing says so itself."""
        from . import rundruf
        return ([rundruf.Toene(level)] + [rundruf.Funk()] * ("rundruf_bluetooth" in on)
                + ([rundruf.Meshtastic(self.settings["funkgeraet"])] if self.settings["funkgeraet"] and "rundruf_meshtastic" in on else []))

    def listen_to_all(self, on=None):
        from . import rundruf
        if self.phone_holds_mic():
            return
        if on is None:
            return self.before_listening(self.listen_to_all)
        self.leave_sound()
        self.sound_way, self.sound_open_now, self.sound_met = None, False, False
        small = {"wrap": True, "xalign": 0, "css_classes": ["lichat-subtitle"]}
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6, margin_start=16, margin_end=16, margin_top=4, margin_bottom=6, css_classes=["lichat-sound-bar"])
        head, words, title = Gtk.Box(spacing=10), Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, hexpand=True), Gtk.Box(spacing=10)
        title.append(Gtk.Image(icon_name=SIGN, pixel_size=22, css_classes=["lichat-sound-sign"]))
        title.append(Gtk.Label(label="Rundruf", css_classes=["lichat-name", "lichat-sound-sign"]))
        note = Gtk.Label(wrap=True, xalign=0, hexpand=True, accessible_role=Gtk.AccessibleRole.STATUS)
        self.call_without = Gtk.Label(visible=False, **small)
        self.morse_length = Gtk.Label(visible=False, **small)
        for one in (title, note, self.call_without, self.morse_length):
            words.append(one)
        done = Gtk.Button(label="Fertig", css_classes=["flat"], valign=Gtk.Align.START)
        done.connect("clicked", lambda *_: self.leave_sound())
        head.append(words)
        head.append(done)
        box.append(head)
        box.append(Gtk.Label(label=WARNING, **small))
        level = Gtk.LevelBar(max_value=1.0, css_classes=["lichat-level"])
        for offset in (Gtk.LEVEL_BAR_OFFSET_LOW, Gtk.LEVEL_BAR_OFFSET_HIGH, Gtk.LEVEL_BAR_OFFSET_FULL):
            level.remove_offset_value(offset)
        box.append(level)

        self.call_line = Gtk.Box(spacing=8)
        self.call_line.append(Gtk.Label(label="Rufen mit"))
        self.call_ways, self.call_choice = [], Gtk.DropDown()
        self.call_choice.update_property([Gtk.AccessibleProperty.LABEL], ["Rufen mit"])
        self.call_line.append(self.call_choice)
        light = Gtk.Button(label="Licht …", css_classes=["flat"], tooltip_text="Morsen mit Licht, braucht die Kamera")
        light.connect("clicked", lambda *_: self.talk_by_sound(way="morse"))
        self.call_line.append(light)
        box.append(self.call_line)
        stop = Gtk.Button(label="Rundruf abbrechen", halign=Gtk.Align.START, visible=False, css_classes=["flat", "lichat-destructive"])
        box.append(stop)
        again = Gtk.Button(label="Wieder zuhören", halign=Gtk.Align.START, visible=False)
        box.append(again)

        def calling(on):
            stop.set_visible(on)
            self.call_line.set_visible(not on)
            level.set_visible(not on and "ton" in talk.ways)
            self.show_call_length()

        def news():
            self.fill_list()
            if self.current == CALLS:
                self.show_conversation()

        def without(missing):
            missing = {name: "Unter „Was andere sehen“ ausgeschaltet." for id, name in (("rundruf_bluetooth", "Bluetooth"), ("rundruf_meshtastic", "Meshtastic")) if self.way_off(id) and id not in on
                       and (id == "rundruf_bluetooth" or self.settings["funkgeraet"])} | missing
            self.call_without.set_label("\n".join(f"Ohne {what}: {why}" for what, why in missing.items()))
            self.call_without.set_visible(bool(missing))
            level.set_visible("ton" in talk.ways and not talk.sending)
            self.offer_ways(talk.ways)
            self.show_call_length()

        def over(reason):
            note.set_label(reason)
            self.call_without.set_visible(False)
            for one in (level, stop, self.call_line):
                one.set_visible(False)
            again.set_visible(True)
            self.show_call_length()

        def listen_again(*_):
            again.set_visible(False)
            self.call_line.set_visible(True)
            talk.open()
        self.calls_known = self.calls_known or set()
        carriers = self.call_carriers(lambda loud: level.set_value(loud ** 0.5), on)
        for one in carriers:
            if hasattr(one, "known"):          # a phone calls for half a minute: closed and opened again, that is no new call
                one.known = self.calls_known
        talk = rundruf.Ruf(self.account, carriers, note.set_label, news, calling, over, without)
        self.sound_by_light = False
        self.sound_talk, self.sound_note, self.sound_again, self.sound_bar = talk, note, again, box
        stop.connect("clicked", lambda *_: talk.abort())
        again.connect("clicked", listen_again)
        self.call_choice.connect("notify::selected", self.way_chosen)
        self.end_reply()
        self.pane.insert_child_after(box, self.reply_line)
        self.sound_look(True, call=True)
        talk.open()
        self.input.grab_focus()

    def offer_ways(self, ways):
        """What can carry a call right now, and „Alle Wege“. What was chosen before stays chosen as soon as it is there again."""
        from .rundruf import NAMES
        ways = ways + ["alle"] * (len(ways) > 1)
        if ways == self.call_ways:
            return
        self.call_ways = []          # the list changes: nobody has chosen anything
        self.call_choice.set_model(Gtk.StringList.new([NAMES[w] for w in ways]))
        wanted = self.settings["rundrufweg"]
        self.call_choice.set_selected(ways.index(wanted) if wanted in ways else 0)
        self.call_ways = ways

    def way_chosen(self, *_):
        at = self.call_choice.get_selected()
        if at < len(self.call_ways):
            self.set_setting("rundrufweg", self.call_ways[at])
            self.show_call_length()

    def chosen_ways(self):
        at = self.call_choice.get_selected()
        way = self.call_ways[at] if at < len(self.call_ways) else None
        return self.sound_talk.ways if way == "alle" else [way] if way in self.sound_talk.ways else []

    def show_call_length(self):
        """How long it will take, before anything sounds."""
        talk, text = self.sound_talk, self.input.get_text().strip()
        fine, said = talk.outlook(text, self.chosen_ways()) if text and talk.core else (False, "")
        if text and talk.sending:
            fine, said = False, "Dein Rundruf läuft noch. Danach kannst du den nächsten senden."
        self.morse_length.set_label(said or "")
        self.morse_length.set_visible(bool(said))
        self.sound_send.set_sensitive(fine)

    def call_out(self):
        if self.sound_talk.send(self.input.get_text(), self.chosen_ways()):
            self.input.set_text("")
