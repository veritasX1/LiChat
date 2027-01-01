"""Card e18e7a37: LiChat's colour combinations – all there, readable everywhere, Blau as it always was. No window."""
import json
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
    # every name style.css uses has a value in every combination; Blau defines only the accent of libadwaita's
    used = set(re.findall(r"@(lc_\w+)", re.sub(r"/\*.*?\*/", "", (ROOT / "linux/lichat/style.css").read_text(), flags=re.S)))
    for key in ("blau", "petrol", "ptyxis-dracula"):
        for dark in (False, True):
            assert used <= set(farben.named(key, dark)), used - set(farben.named(key, dark))
    for dark in (False, True):            # Blau too: buttons in LiChat's own colour, whatever Ubuntu's accent colour is
        assert f"@define-color accent_bg_color {farben.named('blau', dark)['lc_mine']};" in farben.css("blau", dark)
    # the Fediverse beside it: the shared cases, and never close to either bubble
    cases = json.loads((ROOT / "shared/farben/fediverse-faelle.json").read_text())
    assert (farben.hexa(farben.FEDIVERSE).upper(), farben.hexa(farben.FEDIVERSE_OTHER).upper(), farben.APART) == (cases["farbe"], cases["andere"], cases["abstand"])
    other = []
    for c in own + more:
        for name in ("hell", "dunkel"):
            if name in c or c["id"] == "blau":
                n = {k: farben.rgb(v) for k, v in farben.named(c["id"], name == "dunkel").items() if k in ("lc_fedi", "lc_mine", "lc_theirs")}
                other += [f"{c['id']} {name}"] if n["lc_fedi"] == farben.FEDIVERSE_OTHER else []
                assert min(farben.distance(n["lc_fedi"], n["lc_mine"]), farben.distance(n["lc_fedi"], n["lc_theirs"])) >= cases["abstand"], (c["id"], name)
    assert sorted(other) == sorted(cases["betroffen"]), set(other) ^ set(cases["betroffen"])
    assert [c["name"] for c in farben.search("dracula")][:1] == ["Dracula"]
    # cc5b47c2: with high contrast everything written reaches 4.5, in every combination; without it nothing changes
    white = farben.WHITE
    assert farben.worst(farben.rgb(farben.named("blau", False)["lc_mine"]), [white]) < 4.5, "so ist Blau ohne hohen Kontrast"
    for c in own + more:
        for name in ("hell", "dunkel"):
            if name in c or c["id"] == "blau":
                n = {k: farben.rgb(v) for k, v in farben.named(c["id"], name == "dunkel", True).items()}
                on = [n[f"lc_{g}"] for g in ("ground", "side", "raised", "field", "theirs")]
                for word in ("text", "quiet", "quiet_always", "grey", "tool", "pin_name", "empty", "placeholder", "accent", "action", "read", "pinned", "red", "fedi_text"):
                    assert farben.worst(n[f"lc_{word}"], on) >= 4.48, (c["id"], name, word, farben.worst(n[f"lc_{word}"], on))
                pairs = [("on_mine", "mine"), ("on_mine_quiet", "mine"), ("on_mine", "pill"), ("accent", "suggestion"), ("on_theirs", "theirs")]
                assert all(farben.contrast(n[f"lc_{a}"], n[f"lc_{b}"]) >= 4.48 for a, b in pairs), (c["id"], name)
    assert f"@define-color accent_bg_color {farben.named('blau', False, True)['lc_mine']};" in farben.css("blau", False, strong=True)
    # f94a5d02: light and without high contrast, quieter text and red are readable on the ground, in the sidebar and in dialogs; dark is as it was
    for c in own:
        n = {k: farben.rgb(v) for k, v in farben.named(c["id"], False).items() if v.startswith("#")}
        if c["id"] == "blau" or "hell" in c:
            for word in ("quiet", "quiet_always", "grey", "empty", "red"):
                assert farben.worst(n[f"lc_{word}"], [n[f"lc_{g}"] for g in ("ground", "side", "raised")]) >= 4.5, (c["id"], word)
            assert n["lc_red"] == (215, 0, 21)
    dark = farben.named("blau", True)
    assert (dark["lc_quiet"], dark["lc_grey"], dark["lc_red"]) == ("rgba(235, 235, 245, 0.6)", "#8e8e93", "#ff3b30")
    assert dark["lc_quiet_always"] == dark["lc_quiet"], "„An:“ war auf Dunkel nicht zu lesen"
    print("Farben: alles in Ordnung")


if __name__ == "__main__":
    main()
