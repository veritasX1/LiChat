"""Makes the small invented recordings here and faelle.json (7a56fb6b): python3 shared/aufnahmen/machen.py. FLAC is not among them: every platform writes it
anew in its own way, there the samples count."""
import hashlib
import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1] / "linux"), str(HERE.parents[1] / "linux/tests"), str(HERE.parents[1] / "server")]
from lichat import tonspur  # noqa: E402
import test_tonspur as t  # noqa: E402

with tempfile.TemporaryDirectory() as folder:
    maker = t.Files()
    maker.root = Path(folder)
    made = {name: maker.recording(name, seconds=0.3).read_bytes() for name in ("mp3", "vbr.mp3", "mono22.mp3", "wav", "ulaw.wav", "ogg", "opus")}
    other = {name: maker.recording(name, 660, seconds=0.3).read_bytes() for name in ("mp3", "ogg", "opus")}
    words = t.WORDS.encode()
    broken = bytearray(made["ogg"])
    broken[-60] ^= 1
    files = {**{f"einfach.{name}": data for name, data in made.items()}, **{f"zwei.{name}": made[name] + other[name] for name in other}, "dahinter.mp3": made["mp3"] + words * 4,
             "davor.mp3": words + made["mono22.mp3"], "dahinter.wav": made["wav"] + words * 4, "beschaedigt.ogg": bytes(broken), "abgeschnitten.wav": made["wav"][:-9]}
    cases = []
    for name, data in files.items():
        (HERE / name).write_bytes(data)
        target = Path(folder) / "aus"
        try:
            ending, kind = tonspur.clean(HERE / name, target)
            cases.append({"datei": name, "endung": ending, "art": kind, "sauber": hashlib.sha256(target.read_bytes()).hexdigest()})
        except tonspur.Unclear:
            cases.append({"datei": name, "sauber": None})
    (HERE / "faelle.json").write_text(json.dumps(cases, ensure_ascii=False, indent=1) + "\n")
