"""The first start and one's own Mastodon account in the window (3f187e40): a made-up provider in this process, invented people, no browser – the
test goes where the browser would. Only in an invisible session. Pictures with --shots <folder>."""
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from wsgiref.simple_server import make_server

from test_gui_lang import SCRATCH, Quiet, Threading, headless_only, settle, until
from test_gui_fotos import shot, walk

from gi.repository import Adw, GLib, Gtk  # noqa: E402

from lichat import app as app_module, masto, masto_bilder  # noqa: E402
from lichat.account import Account  # noqa: E402
from lichat.konten import Alone, Together  # noqa: E402
from lichat.start_view import MastoSignIn  # noqa: E402
from lichat_server.app import create_app  # noqa: E402
from mastodon_anbieter import Provider  # noqa: E402


def button(root, label):
    return next(w for w in walk(root) if isinstance(w, Gtk.Button) and (w.get_label() == label or any(
        isinstance(c, Gtk.Label) and c.get_label() == label for c in walk(w))))


def says(root, text):
    return any(isinstance(w, Gtk.Label) and w.get_mapped() and text in w.get_label() for w in walk(root))


def main():
    headless_only()
    swallowed, show = [], sys.excepthook           # GTK only prints what goes wrong in a click: here it counts
    sys.excepthook = lambda kind, error, trace: (swallowed.append(repr(error)), show(kind, error, trace))
    server = create_app(str(Path(SCRATCH) / "server"), public="https://chat.example.org")
    server.store.set_who_invites("alle")
    httpd = make_server("127.0.0.1", 0, server, handler_class=Quiet, server_class=Threading)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_port}"
    max_ = Account.register(Path(SCRATCH) / "max", url, server.store.create_invite(), "max")
    provider = Provider()
    masto.base_of = lambda _server: provider.url
    opened = []
    MastoSignIn.open_browser = lambda page: opened.append(page.login.url)
    Adw.init()
    app_module.load_css()
    app = Adw.Application(application_id="io.github.veritasx1.LiChat.Mastodon")
    app.register(None)
    app_module.DEFAULTS["erklaert"] = True
    folder = Path(SCRATCH) / "erika"
    win = app_module.Window(app, folder=folder, separate=True)
    win.present()
    settle(0.8)

    # ---- the first start: three ways
    assert says(win, "Willkommen bei LiChat") and not (folder / "account.json").exists()
    shot(win, "start-1.png")
    # 86741e56: the invitation alone on top, the rest under its own heading
    assert win.start_ways.get_row_at_index(1) is None and says(win.start_ways, "Ich habe eine Einladung")
    assert says(win, "Andere Möglichkeiten") and says(win.start_others, "Mastodon-Account") and says(win.start_others, "Eigenen Server einrichten")
    win.start_others.emit("row-activated", win.start_others.get_row_at_index(1))
    assert says(win, "Dein eigener Server")
    win.show_setup()
    win.start_ways.emit("row-activated", win.start_ways.get_row_at_index(0))
    settle(0.4)
    # pasting: an empty clipboard is said, a copied text is taken
    class Clipboard:
        text = None

        def read_text_async(self, _cancel, then):
            then(self, None)

        def read_text_finish(self, _result):
            if self.text is None:
                raise GLib.Error("nichts da")
            return self.text
    clipboard = Clipboard()
    win.get_clipboard = lambda: clipboard
    win.paste_button.emit("clicked")
    assert says(win, "In der Zwischenablage liegt kein Text.")
    clipboard.text = "  WXYZ-1234\n"
    win.paste_button.emit("clicked")
    assert win.f_invite.get_text() == "WXYZ-1234" and not says(win, "In der Zwischenablage")
    del win.get_clipboard
    shot(win, "start-2-einladung.png")
    win.f_invite.set_text("ABCD-EFGH")
    win.invite_button.emit("clicked")
    settle(0.3)
    assert says(win, "Zu einem Code gehört die Adresse des Servers")
    win.f_server.set_text("http://127.0.0.1:9")
    win.invite_button.emit("clicked")
    until(lambda: says(win, "Diesen Server erreicht LiChat gerade nicht"))
    shot(win, "start-2-kein-server.png")
    win.f_server.set_text(url)
    win.invite_button.emit("clicked")
    until(lambda: says(win, "Wie heißt du?"))
    assert says(win, "Es fehlt noch: Benutzername") and not win.setup_button.get_sensitive() and says(win, "Er bleibt für immer. Ein Kennwort brauchst du nicht.")
    shot(win, "start-3-fehlt.png")
    win.f_server.set_text("")
    assert says(win, "Es fehlt noch: Server und Benutzername")
    win.f_server.set_text(url)
    win.f_first.set_text("Erika")
    win.f_last.set_text("Mustermann")
    assert win.setup_button.get_sensitive() and not says(win, "Es fehlt noch")
    assert win.setup_button.get_label() == "Account erstellen"          # f7ee5e73: there is no account yet to sign in to
    settle(0.2)
    shot(win, "start-3-name.png")
    win.sign_in()
    until(lambda: says(win, "Diese Einladung gilt nicht."))
    assert win.f_invite.get_text() == "ABCD-EFGH" and win.f_first.get_text() == "Erika"
    late = server.store.create_invite()
    server.store.db.execute("UPDATE invites SET expires = 1 WHERE code = ?", (late,))
    server.store.db.commit()
    win.f_invite.set_text(late)
    win.f_first.set_text("Erika")
    win.f_name.set_text("erika")
    win.sign_in()
    until(lambda: says(win, "Diese Einladung ist abgelaufen."))
    win.show_own_server()
    settle(0.4)
    shot(win, "start-4-server.png")

    # ---- Mastodon alone
    win.show_mastodon()
    page = win.masto_page
    page.address.set_text("@erika")
    page.button.emit("clicked")
    assert says(win, "Das ist keine Mastodon-Adresse")
    page.address.set_text("erika@masto")
    settle(0.2)
    assert button(page.servers, "mastodon.social")
    page.address.set_text("@erika@m.example")
    settle(0.3)
    shot(win, "start-5-mastodon.png")
    now = time.time()
    first = provider.write("22", ["1"], "Kommst du am Samstag?", at=now - 7200, unread=False)
    provider.write("1", ["22"], "Ja, gern!", first, at=now - 7100)
    group = provider.write("9", ["1", "22"], "Wer bringt Kuchen mit?", at=now - 600)
    page.button.emit("clicked")
    until(lambda: opened)
    urllib.request.urlopen(provider.allow(opened[-1], yes=False), timeout=5).close()
    until(lambda: says(win, "Du hast LiChat den Zugriff nicht erlaubt"))
    assert page.address.get_text() == "@erika@m.example"
    page.button.emit("clicked")
    until(lambda: len(opened) == 2)
    settle(0.3)
    shot(win, "start-6-wartet.png")
    urllib.request.urlopen(provider.allow(opened[-1]), timeout=5).close()
    until(lambda: isinstance(win.account, Together) and len(win.account.chats) == 2)
    assert win.alone and isinstance(win.account.lichat, Alone) and not (folder / "account.json").exists()
    me = win.masto
    couple = next(c for c in me.chats if len(me.members(c)) == 1)
    trio = next(c for c in me.chats if len(me.members(c)) == 2)
    until(lambda: win.list.get_row_at_index(1) is not None)
    began = time.monotonic()
    win.open_chat(couple)
    assert time.monotonic() - began < 0.1, "Öffnen dauert zu lange"
    until(lambda: says(win.pane, "Kommst du am Samstag?"))           # the history came in the background
    settle(0.4)
    assert says(win.pane, "Ja, gern!") and says(win.title_box, "max@b.example") and win.attach_button.get_visible() and not win.mic.get_visible()
    shot(win, "mastodon-1-gespraech.png")

    # writing, answering, editing, taking back
    def last():
        return me.messages(couple)[-1]
    win.input.set_text("Ich bringe Kuchen mit")
    win.send()
    until(lambda: last().get("masto_id") and last()["text"] == "Ich bringe Kuchen mit")
    assert not win.input.get_text()
    edited = lambda: sum(isinstance(w, Gtk.Label) and w.get_label() == "Bearbeitet" and not isinstance(w.get_parent(), Gtk.Button) for w in walk(win.bubbles))
    win.start_reply(me.messages(couple)[0])
    assert win.reply_line.get_visible()
    win.input.set_text("Um drei?")
    win.send()
    until(lambda: last().get("masto_id") and last()["text"] == "Um drei?")
    assert last()["antwort"]["text"] == "Kommst du am Samstag?" and provider.posts[last()["masto_id"]]["in_reply_to_id"] == first
    settle(0.3)
    shot(win, "mastodon-2-antwort.png")
    win.start_edit(last())
    win.input.set_text("Um vier?")
    win.send()
    until(lambda: last()["text"] == "Um vier?" and "Um vier?" in provider.posts[last()["masto_id"]]["content"])
    until(lambda: edited() == 1)
    settle(0.3)
    shot(win, "mastodon-14-bearbeitet.png")
    labels = [label for label, _job, _red in win.masto_entries(couple, last())]
    assert labels == ["Antworten", "Kopieren", "Bearbeiten", "Im Browser öffnen …", "Info", "Nachricht zurückziehen …", "Nur hier löschen"], labels
    # Gone over there at once and for good: asked first, and Enter does not do it.
    next(job for label, job, _red in win.masto_entries(couple, last()) if label.startswith("Nachricht zurück"))()
    asked = win.masto_dialog
    assert asked.get_heading() == "Nachricht zurückziehen?" and asked.get_default_response() == asked.get_close_response() == "nein", asked.get_heading()
    asked.close()
    settle(0.3)
    assert not last().get("zurueckgerufen")
    win.message_menu(couple, last(), win.bubble_of[last()["mid"]])
    settle(0.4)
    win.open_menu.popdown()
    win.unsend(couple, last()["mid"])
    until(lambda: last().get("zurueckgerufen"))

    # somebody else's @: asked, sent without it
    count = len(provider.posts)
    win.input.set_text("Frag doch @lena@c.example")
    win.send()
    assert len(provider.posts) == count and win.input.get_text() == "Frag doch @lena@c.example"
    settle(0.4)
    shot(win, "mastodon-3-fremde.png")
    win.masto_dialog.emit("response", "ja")
    win.masto_dialog.force_close()
    until(lambda: len(provider.posts) == count + 1)
    assert last()["text"] == "Frag doch lena bei c.example"

    # the group shows who says what; a new message comes by itself
    win.open_chat(trio)
    until(lambda: says(win.pane, "Wer bringt Kuchen mit?"))
    settle(0.3)
    assert says(win.bubbles, "Lena Beispiel") and says(win.list, "Max, Lena")
    shot(win, "mastodon-4-gruppe.png")
    until(lambda: provider.streams)
    provider.write("22", ["1", "9"], "Ich!", group, at=time.time() + 1)
    until(lambda: says(win.bubbles, "Ich!"))
    assert says(win.bubbles, "Max Mustermann")

    # LiChat is open at this conversation, but nobody looks: it stays unread and is notified (Claude 28.12., Android)
    app.send_notification = lambda *_: None
    until(win.is_active)
    for hide in (lambda: setattr(win, "is_active", lambda: False), lambda: (delattr(win, "is_active"), win.set_visible(False))):      # another window in front; closed
        win.last_notification = None
        hide()
        until(lambda: not win.is_active())
        provider.write("22", ["1", "9"], "Siehst du das?", group, at=time.time() + 1)
        until(lambda: win.last_notification is not None)
        settle(0.5)
        assert me.unread(trio), "gilt als gelesen, obwohl niemand hinsieht"
    # The archive and the tone of a conversation there (c7726964): no notification from it, and it is out of the list
    win.account.set_tone(trio, "vogel")
    assert win.tone_for(trio) == "vogel" and win.many_in(trio)
    win.account.set_tone(trio, None)
    win.account.archive(trio, True)
    assert win.account.archived(trio) and trio not in win.account.filtered("alle") and trio in win.account.filtered("archiviert")
    win.last_notification = None
    provider.write("22", ["1", "9"], "Und jetzt?", group, at=time.time() + 1)
    until(lambda: me.chats[trio]["messages"][-1]["text"] == "Und jetzt?")
    settle(0.3)
    assert win.last_notification is None
    win.account.archive(trio, False)
    win.present()
    win.is_active = lambda: True             # the invisible session gives a window shown again no focus
    win.seen_now()
    until(lambda: not me.unread(trio))

    # ---- pictures: chosen, described, waiting with their conversation, sent
    picture = Path(SCRATCH) / "kuchen.jpg"
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=1200x900", "-frames:v", "1", str(picture)], check=True)
    notes = Path(SCRATCH) / "notiz.txt"
    notes.write_text("Hallo")
    masto_bilder.where = lambda address: provider.url + urllib.parse.urlsplit(address).path
    win.open_chat(couple)
    settle(0.3)
    menu = win.attachment_menu(win.attach_button)
    settle(0.3)
    names = [w.get_label() for w in walk(menu) if isinstance(w, Gtk.Label) and w.get_label()]
    menu.popdown()
    assert names == ["Kamera", "Fotos"], names
    win.take_files([picture, notes])
    until(lambda: len(win.staged) == 1)
    assert win.notice.get_label() == "Über Mastodon sendet LiChat nur Fotos."
    win.show_notice(None)
    dialog = win.photo_options(0)
    settle(0.4)
    assert says(dialog, "Menschen, die das Bild nicht sehen") and not any(isinstance(w, Adw.SwitchRow) for w in walk(dialog))
    win.photo_words.set_text("Ein Testbild mit Farben")
    settle(0.2)
    shot(win, "mastodon-10-beschreibung.png")
    dialog.emit("response", "fertig")
    dialog.force_close()
    settle(0.3)
    assert win.staged[0].alt == "Ein Testbild mit Farben"
    until(lambda: me.draft_photos(couple) and me.draft_photos(couple)[0].get("alt"))
    win.open_chat(trio)
    settle(0.4)
    assert not win.staged
    win.open_chat(couple)
    until(lambda: win.staged and win.staged[0].alt == "Ein Testbild mit Farben")
    win.input.set_text("Schau mal")
    win.send()
    until(lambda: last().get("masto_id") and last().get("anhaenge"))
    assert last()["text"] == "Schau mal" and last()["anhaenge"][0]["alt"] == "Ein Testbild mit Farben" and not win.staged and not me.draft_photos(couple)

    def pictures():
        return [w for w in walk(win.bubble_of[last()["mid"]]) if w.has_css_class("lichat-masto-picture")]
    until(lambda: pictures() and any(isinstance(w, Gtk.Picture) for w in walk(pictures()[0])))
    assert not provider.loaded, "das eigene Bild kommt nicht aus dem Netz"
    began = time.monotonic()
    win.show_conversation()
    assert time.monotonic() - began < 0.1
    # from the other side: one as it is, one marked as sensitive – loaded only after a click
    provider.media.update({"1": (picture.read_bytes(), "Ein Kuchen"), "2": (picture.read_bytes(), None)})
    provider.write("22", ["1"], "Und hier", last()["masto_id"], at=time.time() + 2, media_attachments=[provider.picture("1")])
    until(lambda: last()["text"] == "Und hier" and pictures() and any(isinstance(w, Gtk.Picture) for w in walk(pictures()[0])))
    provider.write("22", ["1"], "Vorsicht", last()["masto_id"], at=time.time() + 3, media_attachments=[provider.picture("2")], sensitive=True)
    until(lambda: last()["text"] == "Vorsicht" and pictures())
    settle(0.5)
    assert provider.loaded == [("/klein/1.jpg", None)] and says(pictures()[0], "Heikler Inhalt"), provider.loaded
    shot(win, "mastodon-11-bilder.png")
    pictures()[0].emit("clicked")
    until(lambda: any(isinstance(w, Gtk.Picture) for w in walk(pictures()[0])))
    assert [p for p, _ in provider.loaded] == ["/klein/1.jpg", "/klein/2.jpg"]
    # taken back over there while it is open: seen within a minute, but nobody is asked while nobody looks
    number = provider.write("22", ["1"], "Verschrieben", last()["masto_id"], at=time.time() + 3.5)
    until(lambda: last()["text"] == "Verschrieben" and says(win.bubbles, "Verschrieben"))
    # changed over there: the new words, and „Bearbeitet“ under them without anything to click (0801ea2f)
    before = edited()
    provider.posts[number].update(content="<p>Verschrieben, neu</p>", edited_at=time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(time.time() + 5)))
    win.is_active = lambda: True
    win.masto_look()
    until(lambda: says(win.bubbles, "Verschrieben, neu") and not win.masto_looking)
    assert edited() == before + 1, "Bearbeitet fehlt"
    settle(0.3)
    shot(win, "mastodon-15-bearbeitet-andere.png")
    del provider.posts[number]
    many = lambda: sum(c[:2] == ("GET", "/api/v1/statuses") for c in provider.calls)
    before, win.is_active = many(), lambda: False
    win.masto_look()
    settle(0.5)
    assert many() == before and not last().get("zurueckgerufen")
    win.is_active = lambda: True
    win.masto_look()
    until(lambda: me.messages(couple)[-1].get("zurueckgerufen") and not win.masto_looking)
    settle(0.3)
    assert not says(win.bubbles, "Verschrieben") and says(win.bubbles, "gelöscht")
    me.delete_message(couple, last()["mid"])
    win.show_conversation()

    # behind a content warning: one click there shows them all, nothing is loaded before
    provider.media.update({"3": provider.media["2"], "4": provider.media["2"]})
    provider.write("22", ["1"], "Drei davon", last()["masto_id"], at=time.time() + 4, media_attachments=[provider.picture(n) for n in "234"], sensitive=True, spoiler_text="Essen")
    until(lambda: last()["text"] == "Drei davon")
    settle(0.5)
    assert last()["hinweis"] == "Essen" and not pictures() and len(provider.loaded) == 2, provider.loaded
    warning = lambda: next(w for w in walk(win.bubble_of[last()["mid"]]) if w.has_css_class("lichat-fedi-hint"))
    height = lambda: round(warning().compute_bounds(win)[1].get_y())
    place = height()
    assert win.stick
    warning().emit("clicked")
    until(lambda: len(pictures()) == 3 and all(any(isinstance(w, Gtk.Picture) for w in walk(p)) for p in pictures()))
    settle(0.5)
    shot(win, "mastodon-13-inhaltswarnung.png")
    # no room below: up as far as needed, at most to the upper edge – three pictures are higher than the window
    top = win.scroller.compute_bounds(win)[1].get_y()
    assert place > 400 and top <= height() <= top + 60, (place, top, height())
    place = height()
    # what comes now is below what is read: told of, not jumped to
    provider.write("22", ["1"], "Noch etwas", last()["masto_id"], at=time.time() + 5)
    until(lambda: last()["text"] == "Noch etwas" and win.new_pill.get_visible())
    settle(0.3)
    drei = me.messages(couple)[-2]["mid"]
    warning = lambda: next(w for w in walk(win.bubble_of[drei]) if w.has_css_class("lichat-fedi-hint"))
    assert abs(height() - place) <= 2, (place, height())
    warning().emit("clicked")
    settle(0.6)
    assert not any(w.has_css_class("lichat-masto-picture") for w in walk(win.bubble_of[drei])) and win.at_end()
    # the end is in view again: the next one is followed as ever
    provider.write("22", ["1"], "Und noch etwas", last()["masto_id"], at=time.time() + 6)
    until(lambda: last()["text"] == "Und noch etwas")
    settle(0.5)
    assert win.stick and win.at_end()
    # further up, not at the end: open and close leave it where it is
    adjustment = win.scroller.get_vadjustment()
    adjustment.set_value(max(0, adjustment.get_value() - 150))
    settle(0.3)
    place = height()
    assert not win.stick
    warning().emit("clicked")
    settle(0.5)
    assert top <= height() <= place, (place, height())
    place = height()
    adjustment.set_value(adjustment.get_value() + 40)                 # whoever scrolls then is not pulled back
    settle(0.5)
    assert abs(place - 40 - height()) <= 2, (place, height())
    adjustment.set_value(adjustment.get_value() - 40)
    settle(0.3)
    warning().emit("clicked")
    settle(0.5)
    # shorter than before: it stays, unless the conversation now ends above the lower edge
    assert abs(height() - place) <= 2 or win.at_end(), (place, height())
    win.to_end()
    settle(0.3)
    one = next(m for m in me.messages(couple) if m["text"] == "Und hier")
    win.view_masto_picture(couple, one, 0)
    until(lambda: says(win.masto_viewer, "Ein Kuchen"))
    settle(0.4)
    shot(win.masto_viewer, "mastodon-12-gross.png")
    win.masto_viewer.close()
    assert provider.loaded[-1] == ("/gross/1.jpg", None)

    # a request, and a new conversation: only through Mastodon
    provider.write("5", ["1"], "Kennst du mich noch?", at=time.time() + 2, asks=True)
    me.soon()
    me.fetch()
    win.fill_list()
    until(lambda: win.requests_button.get_visible())
    win.show_requests()
    settle(0.5)
    shot(win, "mastodon-5-anfrage.png")
    cid, = me.requests
    win.account.fedi_accept(cid)
    win.requests_dialog.force_close() if hasattr(win, "requests_dialog") else None
    settle(0.3)
    win.start_composing()
    assert win.fedi_here() and not win.net_line.get_visible() and says(win.title_box, "Du schreibst als erika@m.example")
    win.to_entry.set_text("@lena@c.example")
    win.input.set_text("Hallo Lena")
    settle(0.2)
    shot(win, "mastodon-6-neu.png")
    win.send()
    until(lambda: win.current and me.title(win.current) == "Lena Beispiel" and me.messages(win.current)[-1].get("masto_id"))

    # not private: nothing more goes out until the person wants it
    provider.make_public, width = True, win.get_width()
    win.input.set_text("Geheim")
    win.send()
    until(lambda: me.not_private and not win.input_line.get_visible())
    settle(0.3)
    assert not any(p["visibility"] == "public" for p in provider.posts.values())
    assert not win.notice.get_visible() and win.get_width() == width, "die Meldung zieht das Fenster breiter"
    shot(win, "mastodon-7-nicht-privat.png")
    provider.make_public = False
    win.show_masto()
    settle(0.4)
    shot(win, "mastodon-8-konto.png")
    button(win.masto_dialog, "Wieder über diesen Server senden").emit("clicked")
    until(lambda: win.input_line.get_visible())

    # ---- an invitation later on: both in one list, both in their own net
    win.show_invitation()
    win.f_server.set_text(url)
    win.f_invite.set_text(max_.new_invite()[0])
    win.f_name.set_text("erika")
    win.sign_in()
    until(lambda: isinstance(win.account, Together) and not win.alone, 30)
    until(lambda: win.current and win.account.title(win.current) == "max")
    me = win.masto
    assert not win.fedi_here() and win.attach_button.get_visible()
    win.input.set_text("Hallo in LiChat")
    win.send()
    until(lambda: any(m.get("text") == "Hallo in LiChat" and m.get("status") == "gesendet" for m in win.account.chats[win.current]["messages"]), 20)
    assert not any("Hallo in LiChat" in p["content"] for p in provider.posts.values())
    until(lambda: win.list.get_row_at_index(4) is not None)
    settle(0.4)
    shot(win, "mastodon-9-beide.png")
    win.start_composing()
    assert win.net_line.get_visible() and not win.fedi_here(), "LiChat bleibt die Vorgabe"

    # signing out: Mastodon goes, LiChat stays
    win.ask_masto_leave()
    win.masto_dialog.emit("response", "ja")
    win.masto_dialog.force_close()
    until(lambda: not isinstance(win.account, Together))
    assert isinstance(win.account, Account) and not provider.tokens and not list((folder / "mastodon").glob("*/konto.json"))
    settle(0.4)
    assert not swallowed, swallowed
    print("ALLES OK", flush=True)
    win.stop()
    provider.close()


if __name__ == "__main__":
    sys.exit(main())
