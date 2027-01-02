"""Makes faelle.json: the numbers two devices show while they are linked. Written from the description alone, without the apps' code."""
import base64
import hashlib
import json
from pathlib import Path

sha = lambda *parts: hashlib.sha256("\n".join(parts).encode()).hexdigest()
MARK = sha("LiChat-Kopplung-3")[:8]


def case(name, code, user, old, new, salt, r):
    plain = "".join(c for c in code.upper() if c.isalnum())
    a, n = (base64.b64encode(bytes.fromhex(k)).decode() for k in (old, new))
    nonce = MARK + r + sha("LiChat-Gegenstueck-3", plain, user, a, r)[:40]
    number = int(sha("LiChat-Kopplung-3", plain, user, n, salt, nonce)[:16], 16) % 1_000_000
    return {"name": name, "code": code, "person": user, "schluessel_a": a, "schluessel_n": n, "salz": salt, "r": r,
            "festlegung": sha("LiChat-Festlegung-3", n, salt), "zufall": nonce, "zahl": f"{number // 1000:03d} {number % 1000:03d}"}


key = lambda text: hashlib.sha256(text.encode()).hexdigest()
cases = [case("gewöhnlich", "H7KM-29QX", "erika", key("a1"), key("n1"), key("s1"), key("r1")[:16]),
         case("Code klein und mit Leerzeichen", " h7km 29qx ", "erika", key("a1"), key("n1"), key("s1"), key("r1")[:16]),
         case("Name mit Server und Umlaut", "ABCD-2345", "jürgen@beispiel.de", key("a2"), key("n2"), key("s2"), "0" * 16)]
# a number with zeros in front: both halves keep their three digits
n = next(i for i in range(100000) if case("", "ABCD-2345", "max", key("a3"), key("n3"), key(f"s{i}"), key("r3")[:16])["zahl"].startswith("00"))
cases.append(case("führende Nullen", "ABCD-2345", "max", key("a3"), key("n3"), key(f"s{n}"), key("r3")[:16]))
first = cases[0]
flip = lambda text, at: text[:at] + ("0" if text[at] != "0" else "1") + text[at + 1:]
wrong = [{"name": "anderer Schlüssel", "schluessel_a": cases[2]["schluessel_a"], "zufall": first["zufall"], "gilt": False},
         {"name": "r verändert", "schluessel_a": first["schluessel_a"], "zufall": flip(first["zufall"], 8), "gilt": False},
         {"name": "letzte Ziffer verändert", "schluessel_a": first["schluessel_a"], "zufall": flip(first["zufall"], 63), "gilt": False},
         {"name": "ohne Kennung (1.4 und älter)", "schluessel_a": first["schluessel_a"], "zufall": flip(first["zufall"], 0), "gilt": False, "alt": True},
         {"name": "richtig", "schluessel_a": first["schluessel_a"], "zufall": first["zufall"], "gilt": True}]
old = {"schluessel_n": first["schluessel_n"], "salz": first["salz"], "festlegung": sha("LiChat-Festlegung-2", first["schluessel_n"], first["salz"])}
Path(__file__).with_name("faelle.json").write_text(json.dumps(
    {"was": "Prüfzahl beim Koppeln. A: das vorhandene Gerät, N: das neue. faelle: was beide errechnen. gegenstueck: ob der Schlüssel zu „zufall“ gehört, "
            "mit Code und Person des ersten Falls; alt: das andere Gerät hat eine ältere Fassung. festlegung_alt: so legt sich ein neues Gerät mit 1.4 fest.",
     "kennung": MARK, "faelle": cases, "gegenstueck": wrong, "festlegung_alt": old}, ensure_ascii=False, indent=1) + "\n")
