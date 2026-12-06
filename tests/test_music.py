"""Self-checks for bundled music and cue sheets. Run: py -3 tests/test_music.py"""
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

TMP = Path(tempfile.mkdtemp(prefix="cf_music_"))
MUSIC = TMP / "music"
MUSIC.mkdir()
os.environ["CLIPFORGE_MUSIC"] = str(MUSIC)  # must precede the import: read at import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import cf  # noqa: E402
import music  # noqa: E402

# Part A: bundled music
hype = music.tracks("hype")
bundled = cf.ROOT / "assets" / "music"
assert len(hype) == 2, f"expected 2 bundled hype tracks, got {hype}"
assert all(bundled in p.parents for p in hype), f"not under assets/music: {hype}"
cr = music.credit(hype[0])
assert cr and ("CC BY" in cr or "CC0" in cr), f"bad credit: {cr!r}"

(MUSIC / "hype").mkdir()
mine = MUSIC / "hype" / "mine.mp3"
mine.touch()
try:
    assert music.tracks("hype") == [mine], f"user track should win: {music.tracks('hype')}"
    assert music.credit(mine) is None, "user track must have no credit"
finally:
    mine.unlink()

entries = json.loads((bundled / "tracks.json").read_text(encoding="utf-8"))
if isinstance(entries, dict):
    entries = entries.get("tracks", list(entries.values()))
for e in entries:
    assert (bundled / e["file"]).exists(), f"missing file {e['file']}"
    for k in ("file", "mood", "title", "artist", "license", "source_page", "credit"):
        assert k in e, f"{e.get('file')}: missing key {k}"
    assert e["license"] in ("CC BY 4.0", "CC0"), f"bad license {e['license']}"

total = sum(p.stat().st_size for p in (cf.ROOT / "assets").rglob("*") if p.is_file())
assert total < 40 * 1024 * 1024, f"assets too big: {total}"
for m in cf.MOODS:
    assert any(e["mood"] == m for e in entries), f"no bundled track for mood {m}"

# Part B: cue sheets
drop = TMP / "drop.wav"
cf.run(["ffmpeg", "-y", "-f", "lavfi", "-i",
        "aevalsrc='if(lt(t,8),0.03*sin(2*PI*220*t),0.5*sin(2*PI*900*t)*exp(-60*mod(t,0.5)))':s=44100:d=16",
        str(drop)])
music.CUES_CACHE = TMP / "cues"

c = music.cues(drop)
assert abs(c["bpm"] - 120) <= 2, f"bpm {c['bpm']}"
assert c["drops"] and abs(c["drops"][0] - 8.0) <= 0.15, f"drops {c['drops']}"
assert c["strong"], "no strong beats"
assert all(s["t"] >= 7.5 for s in c["strong"]), f"strong too early: {c['strong']}"
assert all(0 <= s["strength"] <= 1 for s in c["strong"]), "strength out of range"

files = list(music.CUES_CACHE.glob("*.json"))
assert len(files) == 1, f"expected 1 cache file, got {files}"
mt = files[0].stat().st_mtime_ns
orig = subprocess.run


def boom(*a, **k):
    raise AssertionError("ffmpeg ran")


subprocess.run = boom
try:
    c2 = music.cues(drop)
finally:
    subprocess.run = orig
assert c2 == c, "cached cues differ"
assert files[0].stat().st_mtime_ns == mt, "cache rewritten"

s, w = music.start_for(c, 3)
assert abs(s - 5.0) <= 0.15 and w is None, (s, w)
s, w = music.start_for(c, 12)
assert s == 0.0 and w and "drop lands at" in w, (s, w)
s, w = music.start_for({"bpm": 120, "beats": [], "strong": [], "drops": []}, 3)
assert s == 0.0 and w, (s, w)


def mean_db(start):
    bed = TMP / f"bed{start}.wav"
    music.make_bed(bed, 4.0, track=drop, start=start, volume=1.0, fade_in=0.01, fade_out=0.01)
    err = cf.run(["ffmpeg", "-i", str(bed), "-af", "volumedetect", "-f", "null", "-"]).stderr
    return float(re.search(r"mean_volume:\s*(-?[\d.]+) dB", err).group(1))


loud, quiet = mean_db(8.0), mean_db(0.0)
assert loud > quiet + 3, f"start=8 should hit the loud part ({loud} vs {quiet} dB)"

# drop_time: output time of the first drop at/after start
assert music.drop_time({"drops": [5.0]}, 0) == 5.0
assert music.drop_time({"drops": [5.0, 30.0]}, 10) == 20.0
assert music.drop_time({"drops": []}, 0) is None
assert music.drop_time({"drops": [5.0]}, 6) is None

print("music: all checks passed")
