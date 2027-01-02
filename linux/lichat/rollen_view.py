"""Who administers a group, in the window (rollen.py, 34cf8ab6, docs/GRUPPEN.md): „Verwalter …“ in the group's info, and who takes over when
the only administrator leaves. The words are those of Android."""

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk  # noqa: E402

from .rollen import OLDER_MANY, OLDER_ONES, and_  # noqa: E402

ABOUT = "Zurzeit dürfen hier alle alles ändern. Mit Verwaltern können nur noch sie Personen entfernen. Was die anderen dürfen, stellst du danach ein."
SECOND = "Mach am besten noch jemanden zum Verwalter: Verliert der einzige Verwalter sein Gerät, kann niemand mehr Personen entfernen oder die Rechte ändern."
GIVE_UP = "Danach kannst du hier keine Personen mehr entfernen und die Rechte nicht mehr ändern. Zurück bekommst du das nur von einem anderen Verwalter."
END = "Danach dürfen wieder alle Personen hinzufügen und entfernen und Name und Bild ändern."


class RolesUI:
    """Part of the window."""

    roles_dialog = None

    def show_roles(self, cid):
        page = self.roles_page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18, margin_start=18, margin_end=18, margin_top=12, margin_bottom=24)
        view = Adw.ToolbarView(content=Gtk.ScrolledWindow(child=page, hscrollbar_policy=Gtk.PolicyType.NEVER, propagate_natural_height=True))
        view.add_top_bar(Adw.HeaderBar())
        dialog = self.roles_dialog = Adw.Dialog(title="Verwalter", content_width=420, child=view)
        self.roles_cid, self.roles_busy, self.roles_said, self.roles_drawn = cid, False, "", None
        dialog.connect("closed", lambda d: self.roles_dialog is d and setattr(self, "roles_dialog", None))
        self.draw_roles()
        dialog.present(self)

    def roles_now(self):
        account, cid = self.account, self.roles_cid
        with account.lock:
            if cid not in account.chats or account.chats[cid].get("removed"):
                return None
            return account.roles(cid), sorted(account.members(cid), key=lambda n: (n != account.username, account.display(n).lower())), account.too_old_for_roles(cid)

    def roles_look(self):
        """With every news: somebody else may have changed it while the page is open."""
        if self.roles_dialog is not None and not self.roles_busy and self.roles_now() != self.roles_drawn:
            self.draw_roles()

    def roles_job(self, job):
        """One change after the other – the page stands still until the server has it."""
        if self.roles_busy:
            return
        account, cid, dialog = self.account, self.roles_cid, self.roles_dialog
        self.roles_busy, self.roles_said = True, ""
        self.roles_page.set_sensitive(False)

        def done(_result, error):
            if self.roles_dialog is dialog and dialog is not None:
                self.roles_busy, self.roles_said = False, error or ""
                self.draw_roles()
            else:
                self.show_notice(error)
            self.fill_list()
            self.show_conversation()
        self.worker.do(lambda: job(account, cid), done)

    def draw_roles(self):
        page, now = self.roles_page, self.roles_now()
        self.roles_drawn = now
        page.set_sensitive(not self.roles_busy)
        while (child := page.get_first_child()) is not None:
            page.remove(child)
        if now is None:                      # left or thrown out meanwhile
            self.roles_dialog.close()
            return
        roles, members, old = now
        self.roles_dialog.set_content_height(520 if roles is not None else 340 if old else 240)          # a dialog does not grow with what is in it
        me = self.account.username
        text = lambda words, *css: page.append(Gtk.Label(label=words, wrap=True, xalign=0, css_classes=list(css) or ["lichat-subtitle"]))
        if self.roles_said:
            text(self.roles_said, "error")
        if roles is None:
            text(ABOUT)
            if old:
                names = ["Dein anderes Gerät" if n == me else self.account.display(n) for n in old]
                text((OLDER_ONES if len(names) == 1 else OLDER_MANY).format(names=and_(names)), "error")
            begin = Gtk.Button(label="Selbst Verwalter werden", css_classes=["suggested-action", "pill"], halign=Gtk.Align.CENTER, sensitive=not old)
            begin.connect("clicked", lambda *_: self.roles_job(lambda a, cid: a.set_roles(cid)))
            page.append(begin)
            return
        admins = roles["verwalter"]
        mine = me in admins
        if not mine:
            text("Ändern können das nur die Verwalter.")
        elif len(admins) == 1:
            text(SECOND)
        people = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE)
        for name in members:
            shown = self.account.display(name)
            row = Adw.ActionRow(title="Ich" if name == me else GLib.markup_escape_text(shown), subtitle="Verwalter" if name in admins else "")
            row.set_tooltip_text(self.account.full_name(name))
            if mine and (name not in admins or len(admins) > 1):
                label = "Zum Verwalter machen" if name not in admins else "Verwaltung abgeben" if name == me else "Nicht mehr Verwalter"
                button = Gtk.Button(label=label, css_classes=["flat"], valign=Gtk.Align.CENTER)
                button.update_property([Gtk.AccessibleProperty.LABEL], [label if name == me else f"{shown}: {label}"])
                button.connect("clicked", lambda _b, who=name, was=name in admins: self.roles_person(who, was))
                row.add_suffix(button)
            people.append(row)
        page.append(people)
        rights = Gtk.ListBox(css_classes=["boxed-list"], selection_mode=Gtk.SelectionMode.NONE)
        for what, key, how in (("Personen hinzufügen", "hinzufuegen", "everybody_adds"), ("Name und Bild ändern", "benennen", "everybody_names")):
            if not mine:                     # said, not a grey switch (Michelle; Android the same)
                row = Adw.ActionRow(title=what)
                row.add_suffix(Gtk.Label(label="Alle" if roles[key] else "Nur Verwalter", css_classes=["dim-label"]))
                rights.append(row)
                continue
            switch = Adw.SwitchRow(title=f"Alle dürfen {what}", active=roles[key])
            switch.connect("notify::active", lambda s, _p, how=how: self.roles_job(lambda a, cid, to=s.get_active(): a.set_roles(cid, **{how: to})))
            rights.append(switch)
        page.append(rights)
        if mine:
            end = Gtk.Button(label="Gruppe ohne Verwalter …", css_classes=["flat", "lichat-remove"], halign=Gtk.Align.START)
            end.connect("clicked", lambda *_: self.ask_out("Gruppe ohne Verwalter?", END, "Ohne Verwalter", lambda: self.roles_job(lambda a, cid: a.end_roles(cid))))
            page.append(end)

    def roles_person(self, name, was):
        if not was:
            self.roles_job(lambda a, cid: a.make_admin(cid, name))
        elif name == self.account.username:
            self.ask_out("Verwaltung abgeben?", GIVE_UP, "Abgeben", lambda: self.roles_job(lambda a, cid: a.no_admin(cid, name)))
        else:
            self.roles_job(lambda a, cid: a.no_admin(cid, name))

    def heir_choice(self, cid):
        """For „Gespräch verlassen?“ → (what to show, who is chosen), or None: nobody has to take over."""
        first = self.account.successor(cid)
        if first is None:
            return None
        with self.account.lock:
            names = sorted((n for n in self.account.members(cid) if n != self.account.username), key=lambda n: self.account.display(n).lower())
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        label = Gtk.Label(label="Wer verwaltet die Gruppe danach?", xalign=0)
        choice = Gtk.DropDown.new_from_strings([self.account.display(n) for n in names])
        choice.set_selected(names.index(first) if first in names else 0)
        label.set_mnemonic_widget(choice)
        choice.update_property([Gtk.AccessibleProperty.LABEL], [label.get_label()])
        box.append(label)
        box.append(choice)
        return box, lambda: names[choice.get_selected()]
