"""Den Server verwalten:  python3 -m lichat_server.admin <Befehl>

  invite [Notiz]             eine Einladung (14 Tage)
  betreiber-einladung        eine Einladung (1 Tag): Wer sich damit anmeldet, ist Betreiber
  betreiber [Name]           wer Betreiber ist; mit Name: dieses Konto dazu
  betreiber-entfernen <Name> dieses Konto ist kein Betreiber mehr, sonst bleibt alles
  einladen [alle|betreiber]  wer einladen darf; „betreiber“ beendet die offenen Einladungen der anderen
  fassung                    welche Fassung von LiChat hier läuft
  purge                      sofort aufräumen, sonst geschieht das stündlich
  verbund                    Verbindung zu anderen Servern: Einstellungen, bekannte Server, was noch wartet
  verbund-pruefen [Adresse]  ob ein anderer Server zu erreichen ist; ohne Adresse: ob andere diesen hier finden
  server-vergessen <Adresse> ein anderer Server hat einen neuen Schlüssel, und das ist richtig so – beim nächsten Kontakt gilt der neue"""

import os
import sys

from . import RELEASE
from .store import Store
from .verbund import Federation


def main(argv, settings=os.environ):
    store = Store(settings.get("LICHAT_DATA", "./data"))
    if argv == ["fassung"]:
        print(RELEASE)
    elif argv == ["betreiber"]:
        print("\n".join(store.operators()) or "Noch niemand. Mit betreiber-einladung oder betreiber <Name> legst du es fest.")
    elif argv[:1] == ["betreiber"] and len(argv) == 2:
        if not store.set_operator(argv[1].strip().lower()):
            print("Dieses Konto gibt es hier nicht.")
            return 1
        print("ist jetzt Betreiber")
    elif argv[:1] == ["betreiber-entfernen"] and len(argv) == 2:
        if not store.set_operator(argv[1].strip().lower(), on=False):
            print("Dieses Konto ist kein Betreiber.")
            return 1
        print("ist kein Betreiber mehr")
    elif argv == ["einladen"]:
        print(store.who_invites())
    elif argv in (["einladen", "alle"], ["einladen", "betreiber"]):
        ended = store.set_who_invites(argv[1])
        print("Jetzt können alle einladen." if argv[1] == "alle" else f"Jetzt lädt nur der Betreiber ein. Beendete Einladungen: {ended}")
        if argv[1] == "betreiber" and not store.operators():
            print("Es gibt noch keinen Betreiber. Mit betreiber <Name> legst du ihn fest.", file=sys.stderr)
    elif argv[:1] == ["invite"] or argv == ["betreiber-einladung"]:
        public = settings.get("LICHAT_OEFFENTLICH", "").strip().rstrip("/")
        code = store.create_invite(" ".join(argv[1:])) if argv[0] == "invite" else store.create_operator_invite()
        print(code)
        # the link (page with QR) on stderr – the code alone stays on stdout
        print(f"{public}/e/{code}" if public else "Kein Link: LICHAT_OEFFENTLICH fehlt. Trag dort die Adresse deines Servers ein, zum Beispiel https://chat.example.org", file=sys.stderr)
    elif argv[:1] == ["purge"]:
        print(f"{store.purge()} alte Nachrichten gelöscht")
    elif argv[:1] == ["server-vergessen"] and len(argv) == 2:
        print("vergessen" if store.forget_server(argv[1].strip().lower()) else "kenne ich nicht")
    elif argv == ["verbund"] or argv[:1] == ["verbund-pruefen"] and len(argv) <= 2:
        others = Federation.from_settings(store, settings.get("LICHAT_ADRESSE", "").strip().lower(), settings)
        if others is None:
            print("Die Verbindung zu anderen Servern ist aus (LICHAT_VERBUND).")
            return 1
        if argv[0] == "verbund-pruefen":
            well, says = others.check(argv[1].strip().lower() if len(argv) == 2 else None)
            print(says)
            return 0 if well else 1
        print(f"Adresse: {others.home}")
        print("Verbunden mit: " + ("allen außer den gesperrten" if others.mode == "alle" else "nur der Liste: " + (", ".join(sorted(others.allowed)) or "(leer)")))
        if others.blocked:
            print("Gesperrt: " + ", ".join(sorted(others.blocked)))
        for address, waiting in store.other_servers():
            print(f"  {address}: " + (f"{waiting} Pakete warten" if waiting else "nichts wartet") + ("" if others.talks_to(address) else ", nicht erlaubt"))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
