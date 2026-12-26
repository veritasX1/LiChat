"""Card e18e7a37: LiChat's colour combinations – all there, readable everywhere, Blau as it always was. No window."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "linux"))
from lichat import farben  # noqa: E402


def main():
    own, more = farben.table()
    assert [c["name"] for c in own] == ["Blau", "Indigo", "Violett", "Beere", "Terrakotta", "Petrol", "Graphit"] and len(more) == 244
    assert len({c["id"] for c in own + more}) == 251 and farben.find("gibt es nicht")["id"] == "blau"
    bad = []
    for c in own[1:] + more:
        for name in ("hell", "dunkel"):
            if name not in c:
                assert farben.is_dark(c["id"], name == "dunkel") == (name != "dunkel")     # its only version decides
                continue
            t = farben.tones(c["id"], name == "dunkel")
            pairs = [("Text", t["text"], t["grounds"]), ("Nebentext", t["quiet"], t["grounds"]), ("eigene Blase", t["on_mine"], [t["mine"]]),
                     ("Akzent", t["accent"], [t["ground"], t["side"], t["dialog"], t["theirs"]])]
            if farben.is_foreign(c):
                pairs.append(("Rot", t["red"], [t["ground"], t["side"], t["theirs"]]))
            bad += [f"{c['name']} {name} {what} {farben.worst(color, grounds):.2f}" for what, color, grounds in pairs if farben.worst(color, grounds) < 4.48]
    assert not bad, "\n".join(bad)
    # every name style.css uses has a value in every combination; Blau defines nothing of libadwaita's
    used = set(re.findall(r"@(lc_\w+)", re.sub(r"/\*.*?\*/", "", (ROOT / "linux/lichat/style.css").read_text(), flags=re.S)))
    for key in ("blau", "petrol", "ptyxis-dracula"):
        for dark in (False, True):
            assert used <= set(farben.named(key, dark)), used - set(farben.named(key, dark))
    assert "accent" not in farben.css("blau", False).replace("lc_accent", "")
    assert [c["name"] for c in farben.search("dracula")][:1] == ["Dracula"]
    print("Farben: alles in Ordnung")


if __name__ == "__main__":
    main()
