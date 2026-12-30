"""LiChat has stopped sending in a conversation and waits for a decision (geraeteliste.py: question()). In the open one the bar asks; in all others this was
only a grey line nobody saw (e1a70e45): now there is a notification, once until it is decided, and a sign in the list as long as it is not."""
from gi.repository import Gio, GLib, Gtk

NOTE = "lichat-frage"
SIGN = "Hier wartet LiChat auf deine Entscheidung"
COVERED = "Bitte ein Gespräch ansehen."


def words(question, title):
    if question["art"] == "andere":
        return f"Die Geräte von {title} sind andere als bisher."
    if len(question["geraete"]) > 1:
        return f"In „{title}“ sind {len(question['geraete'])} Geräte, die nicht bestätigt sind."
    return f"In „{title}“ ist ein Gerät, das nicht bestätigt ist."


def another(told, question):
    """What was told is decided, and now there is a device nobody has heard of (dfdb8f18). As long as one of those told waits, that is enough."""
    return question["art"] == told["art"] == "angehalten" and not told["geraete"].keys() & question["geraete"].keys()


def sign(**where):
    image = Gtk.Image(icon_name="dialog-warning-symbolic", pixel_size=14, css_classes=["lichat-warns"], tooltip_text=SIGN, **where)
    image.update_property([Gtk.AccessibleProperty.LABEL], [SIGN])
    return image


class WarnUI:
    """Part of the window."""

    warned = None               # {conversation: what was asked}: told already, or there when LiChat started

    def questions(self):
        account = self.account
        return {cid: found for cid, chat in list(account.chats.items()) if not chat.get("geloescht") and (found := account.question(cid))}

    def warn_setup(self):
        self.warned = self.questions()

    def warn(self):
        """After every fetch. A muted conversation, too: nothing would go out there any more, without a word."""
        if self.warned is None or self.account is None:
            return
        there = self.questions()
        for cid in [c for c in self.warned if c not in there]:
            self.warned_no_more(cid)
        for cid, question in there.items():
            if cid in self.warned and not another(self.warned[cid], question):
                continue
            person = question["name"] if question["art"] == "andere" else None
            again = person and any(q["art"] == "andere" and q["name"] == person for q in self.warned.values())          # one person, several conversations
            self.warned[cid] = question
            if not again and not (self.is_active() and self.get_visible() and cid == self.current and not self.composing):
                self.warn_note(cid, words(question, self.account.display(person) if person else self.account.title(cid)))

    def warn_note(self, cid, said):
        note = Gio.Notification.new("LiChat")
        note.set_body(said if self.settings["vorschau"] else COVERED)
        note.set_default_action_and_target("app.oeffnen", GLib.Variant.new_string(cid))
        self.last_notification = note
        if self.get_application():
            self.get_application().send_notification(f"{NOTE}-{cid}", note)

    def warned_seen(self, cid, question):
        """The bar in the open conversation says it, or there is nothing to decide any more."""
        if self.warned is None or cid not in self.warned:
            return
        if question is None:
            self.warned_no_more(cid)
        elif self.is_active() and self.get_visible() and self.get_application():
            self.get_application().withdraw_notification(f"{NOTE}-{cid}")

    def warned_no_more(self, cid):
        self.warned.pop(cid, None)
        if self.get_application():
            self.get_application().withdraw_notification(f"{NOTE}-{cid}")
