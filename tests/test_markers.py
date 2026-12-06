"""Self-checks for marker parsing and alignment. Run: py -3 tests/test_markers.py"""
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from markers import merge, minecraft_log  # noqa: E402
from sources import nvidia, steam  # noqa: E402

LOG = """[20:59:58] [Render thread/INFO]: Setting user: Player123
[21:00:05] [Render thread/INFO]: [System] [CHAT] Player123 was slain by Zombie
[21:00:20] [Render thread/INFO]: [System] [CHAT] Steve was slain by Player123 using [Diamond Sword]
[21:00:21] [Render thread/INFO]: [System] [CHAT] Alex fell from a high place
[21:00:30] [Render thread/INFO]: [System] [CHAT] Player123 has made the advancement [Diamonds!]
[21:00:40] [Render thread/INFO]: [Not Secure] [CHAT] <Steve> I drowned lol
[21:00:50] [Render thread/INFO]: [System] [CHAT] [Ethereal] Player123 opened a Legendary Crate!
[21:01:00] [Render thread/INFO]: [System] [CHAT] Player123 fell from a high place
"""

with tempfile.TemporaryDirectory() as d:
    f = Path(d) / "latest.log"
    f.write_text(LOG)
    day = datetime(2026, 12, 1, 21, 5).timestamp()
    os.utime(f, (day, day))  # log ends on 2026-12-01
    start = datetime(2026, 12, 1, 21, 0, 0).timestamp()  # recording began 21:00:00
    rec = {"start": start, "duration": 55.0}
    cfg = {"markers": {"minecraft_log": {"log_dirs": [d]}}}
    prof = {"marker_rules": {"log_regex": [{"pattern": r"{player} opened a (\w+) Crate", "type": "custom",
                                            "label": "{1} crate"}]}}
    got = [(m["time_s"], m["type"], m["label"]) for m in minecraft_log.collect(rec, cfg, prof)]
    assert got == [(5.0, "death", "Player123 was slain by Zombie"), (20.0, "kill", "killed Steve"),
                   (30.0, "achievement", "Diamonds!"), (50.0, "custom", "Legendary crate")], got  # 21:01:00 is past 55 s

# midnight rollover: log ends 2026-12-02, first line is on 2026-12-01
with tempfile.TemporaryDirectory() as d:
    f = Path(d) / "2026-12-02-1.log.gz"
    import gzip
    with gzip.open(f, "wt") as fh:
        fh.write("[23:59:50] [main/INFO]: Setting user: Player123\n"
                 "[00:00:10] [main/INFO]: [System] [CHAT] Player123 drowned\n")
    ev = list(minecraft_log.parse_log(f))
    assert datetime.fromtimestamp(ev[0][0]) == datetime(2026, 12, 2, 0, 0, 10), ev

# merge: same type within 3 s collapses, higher confidence wins, sources kept
m = merge([{"time_s": 10, "type": "kill", "label": "vision", "source": "vision", "confidence": 0.4, "priority": 1},
           {"time_s": 11.5, "type": "kill", "label": "log", "source": "log", "confidence": 0.95, "priority": 2},
           {"time_s": 11, "type": "death", "label": "d", "source": "log", "confidence": 0.9, "priority": 2}])
assert [(x["type"], x["label"], x["sources"]) for x in m] == [("kill", "log", ["vision", "log"]), ("death", "d", ["log"])], m

# NVIDIA names
g, t, ev = nvidia.parse_name("Rust - 2026-08-17 6-36-55 PM - Death")
assert (g, ev, datetime.fromtimestamp(t)) == ("Rust", "Death", datetime(2026, 8, 17, 18, 36, 55))
assert nvidia.event_type("Death") == "death" and nvidia.parse_name("Minecraft 2024.01.02 - 13.45.12.03.DVR")[0] == "Minecraft"

# protobuf decoder (bytes from a real clip.pb header)
assert steam.pb(bytes.fromhex("10dca1421884f39ed2063a03616263")) == {2: [1085660], 3: [1783085444], 7: ["abc"]}
# typed hotkey_log lines: old lines default to manual, unknown types become custom
import json  # noqa: E402
import shutil  # noqa: E402
from markers import hotkey_log  # noqa: E402
import sources  # noqa: E402
from sources import obs  # noqa: E402
import cf  # noqa: E402

T0 = 1_800_000_000.0
with tempfile.TemporaryDirectory() as d:
    f = Path(d) / "markers.jsonl"
    f.write_text("\n".join(json.dumps(x) for x in [
        {"t": T0 + 1, "type": "manual", "label": "old"},
        {"t": T0 + 2, "type": "kill", "label": "killed Steve", "source": "obs_live:minecraft", "confidence": 0.95, "priority": 2},
        {"t": T0 + 3, "type": "bogus", "label": "?"}]) + "\n")
    got = hotkey_log.collect({"start": T0, "duration": 10}, {"markers": {"hotkey_log": {"file": str(f)}}}, {})
    assert [(m["type"], m["confidence"], m["priority"], m["source"]) for m in got] == [
        ("manual", 1.0, 3, "hotkey_log"), ("kill", 0.95, 2, "obs_live:minecraft"), ("custom", 1.0, 2, "hotkey_log")], got

# OBS replay-buffer files are named for the save moment: start = stamp - duration
with tempfile.TemporaryDirectory() as d:
    rp = Path(d) / "Replay 2026-12-01 21-00-30.mp4"
    cf.run(["ffmpeg", "-f", "lavfi", "-i", "testsrc=s=320x240:r=10:d=30", "-c:v", "libx264", "-preset", "ultrafast", rp])
    shutil.copy(rp, Path(d) / "2026-12-01 20-00-00.mp4")
    scfg = {"sources": {"obs": {"folders": [d]}}}
    recs = {r["id"].split(":", 1)[1]: r for r in obs.scan(scfg)}  # no probe here: start is still the save time
    r = recs[rp.name]
    assert r["extra"].get("replay") and r["start"] == datetime(2026, 12, 1, 21, 0, 30).timestamp(), r
    sources.prepare(r, scfg)
    t21 = datetime(2026, 12, 1, 21, 0, 0).timestamp()
    assert abs(r["start"] - t21) < 0.5 and abs(r["duration"] - 30) < 0.5, r
    sources.prepare(r, scfg)  # idempotent: start is not shifted again
    assert abs(r["start"] - t21) < 0.5, r
    n = recs["2026-12-01 20-00-00.mp4"]
    sources.prepare(n, scfg)
    assert abs(n["start"] - datetime(2026, 12, 1, 20, 0, 0).timestamp()) < 0.5, n

# OBS chapter titles carry the marker type ("Kill: x" / "Chat: x"); plain titles are manual
from markers import obs_chapters  # noqa: E402

with tempfile.TemporaryDirectory() as d:
    meta, f = Path(d) / "meta.txt", Path(d) / "c.mp4"
    meta.write_text(";FFMETADATA1\n" + "".join(
        f"[CHAPTER]\nTIMEBASE=1/1000\nSTART={i * 2000}\nEND={i * 2000 + 2000}\ntitle={t}\n"
        for i, t in enumerate(["Start", "Kill: killed Steve", "Chat: <Steve> hi", "my moment"])))
    cf.run(["ffmpeg", "-f", "lavfi", "-i", "testsrc=s=320x240:r=10:d=8", "-i", meta, "-map_metadata", "1",
            "-c:v", "libx264", "-preset", "ultrafast", f])
    ms = obs_chapters.collect({"path": str(f)}, {}, {})
    assert [(m["time_s"], m["type"], m["label"]) for m in ms] == [
        (2.0, "kill", "killed Steve"), (4.0, "chat", "<Steve> hi"), (6.0, "manual", "my moment")], ms
    assert [m["priority"] for m in ms] == [2, 2, 3], ms

print("markers: all checks passed")
