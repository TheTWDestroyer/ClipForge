"""End-to-end smoke test on synthetic footage: analyze -> preview render -> final montage (+ OTIO).

Run: py -3 tests/smoke.py   (needs ffmpeg; ~1 minute). Leaves its files in a temp folder it prints.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))
from cf import probe, run  # noqa: E402

T = Path(tempfile.mkdtemp(prefix="clipforge_smoke_"))
(T / "rec").mkdir()
(T / "logs").mkdir()
REC = T / "rec" / "2026-12-01 21-00-00.mkv"

# 60 s recording: red death tint at 5-6.5 s, loud audio at 20-22 s and 40-41 s
run(["ffmpeg", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=60", "-f", "lavfi", "-i", "sine=f=220:d=60",
     "-filter_complex", "[0:v]drawbox=c=0x6E1919@1:t=fill:enable='between(t,5,6.5)'[v];"
     "[1:a]volume='if(between(t,20,22)+between(t,40,41),1.0,0.03)':eval=frame[a]",
     "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", REC])
# 120 BPM click track as music
run(["ffmpeg", "-f", "lavfi", "-i", "aevalsrc='0.8*sin(2*PI*900*t)*exp(-60*mod(t-0.25+10,0.5))*gte(t,0.25)':s=44100:d=20",
     T / "click120.wav"])
(T / "logs" / "latest.log").write_text(
    "[20:59:58] [Render thread/INFO]: Setting user: Player123\n"
    "[21:00:06] [Render thread/INFO]: [System] [CHAT] Player123 was slain by Zombie\n"
    "[21:00:20] [Render thread/INFO]: [System] [CHAT] Steve was slain by Player123 using [Diamond Sword]\n"
    "[21:00:24] [Render thread/INFO]: [System] [CHAT] Alex was slain by Player123\n"
    "[21:00:30] [Render thread/INFO]: [System] [CHAT] Player123 has made the advancement [Diamonds!]\n")
stamp = datetime(2026, 12, 1, 21, 5).timestamp()
for f in (T / "logs" / "latest.log", REC):
    os.utime(f, (stamp, stamp))
(T / "markers.jsonl").write_text(json.dumps({"t": datetime(2026, 12, 1, 21, 0, 45).timestamp(), "label": "sick build"}) + "\n")
cfg = {"player_name": "Player123", "work_dir": str(T / "work"),
       "sources": {"obs": {"enabled": True, "folders": [str(T / "rec")]}, "steam": {"enabled": False},
                   "nvidia": {"enabled": False}},
       "markers": {"minecraft_log": {"log_dirs": [str(T / "logs")]}, "hotkey_log": {"file": str(T / "markers.jsonl")}}}
(T / "config.json").write_text(json.dumps(cfg))
prof = json.loads((ROOT / "profiles" / "minecraft.json").read_text(encoding="utf-8"))
prof["marker_sources"].append("vision_detect")
(T / "test_profile.json").write_text(json.dumps(prof), encoding="utf-8")
(T / "nomusic").mkdir()
env = dict(os.environ, CLIPFORGE_CONFIG=str(T / "config.json"), CLIPFORGE_MUSIC=str(T / "nomusic"))  # bundled music


def py(*args):
    p = subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True, env=env, cwd=T)
    assert p.returncode == 0, p.stderr + p.stdout
    return p.stdout


# 1. analyze
py(SCRIPTS / "analyze.py", f"obs:{REC.name}", "--profile", T / "test_profile.json", "--every", "5")
an = json.loads((T / "rec/output/2026-12-01 21-00-00.analysis/analysis.json").read_text())
got = {(m["time_s"], m["type"]) for m in an["markers"]}
assert got == {(6.0, "death"), (20.0, "kill"), (24.0, "kill"), (30.0, "achievement"), (45.0, "manual")}, got
assert "vision_detect" in an["markers"][0]["sources"], an["markers"][0]  # death tint merged into the log death
assert an["contact_sheets"] and any(c["must_include"] for c in an["candidates"])
slim = json.loads(py(SCRIPTS / "analyze.py", f"obs:{REC.name}", "--profile", T / "test_profile.json", "--slim"))
assert any(c[-1] == "MUST" for c in slim["candidates"]) and slim["sheets"], slim

# 2. short-highlight preview with narration, captions and auto callouts
analysis = "rec/output/2026-12-01 21-00-00.analysis/analysis.json"
plan = {"source": str(REC), "preset": "short-highlight", "profile": str(T / "test_profile.json"), "title": "smoke",
        "analysis": analysis, "music": "hype", "captions": "narration",
        "clips": [{"in": 1, "out": 7}, {"in": 17, "out": 26, "transition": {"type": "slideup", "duration": 0.3}},
                  {"in": 40, "out": 48, "transition": "fade"}],
        "overlays": [{"text": "Wait for it...", "style": "hook", "start": 0, "end": 2}],
        "narration": [{"text": "Here is a quick test of the narrator.", "start": 0.5}]}
(T / "short.plan.json").write_text(json.dumps(plan))
log = py(SCRIPTS / "render.py", "short.plan.json", "--preview")
out = T / "rec/output/smoke_short-highlight_preview.mp4"
info = probe(out)
assert (info["width"], info["height"]) == (432, 768) and 20 < info["duration"] < 24, info
# auto SFX: mixed to sfx.wav, and the limiter still holds the final mix under 0 dB
assert (T / "rec/output/.clipforge_work/smoke_short-highlight/sfx.wav").is_file()
vol = subprocess.run([shutil.which("ffmpeg") or "ffmpeg", "-i", str(out), "-af", "volumedetect", "-f", "null", "-"],
                     capture_output=True, text=True).stderr
assert float(re.search(r"max_volume: (-?[\d.]+) dB", vol).group(1)) <= -0.5, vol
# previews write the jpg but don't bake it; segments are deleted after the encode
assert "(jpg only)" in log and out.with_suffix(".jpg").is_file(), log
assert not list((T / "rec/output/.clipforge_work").rglob("seg_*.mkv"))


def gray(*args):
    import numpy as np
    raw = subprocess.run([shutil.which("ffmpeg") or "ffmpeg", "-v", "error", *map(str, args), "-vf", "scale=64:64,format=gray",
                          "-frames:v", "1", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).astype(float)


share = out.with_name(out.stem + ".share.md").read_text(encoding="utf-8")
assert "Music: " in share and "CC BY 4.0" in share.split("## Description")[1].split("## Hashtags")[0], share
assert "smoke_short-highlight_preview.jpg" in share and out.with_suffix(".srt").is_file(), share
log = py(SCRIPTS / "render.py", "short.plan.json", "--validate", "--voice")  # real narration timing, no video
assert "voice   0.50-" in log, log
py(SCRIPTS / "render.py", "short.plan.json", "--preview", "--format", "youtube")  # vertical edit -> landscape
assert (probe(T / "rec/output/smoke_short-highlight_youtube_preview.mp4")["width"]) == 768

# captions default to auto: narration -> narration captions, nothing to caption -> none
auto = {k: v for k, v in plan.items() if k != "captions"}
(T / "auto.plan.json").write_text(json.dumps(auto))
assert "captions: auto (narration)" in py(SCRIPTS / "render.py", "auto.plan.json", "--validate")
quiet = {k: v for k, v in auto.items() if k not in ("narration", "analysis")}
(T / "quiet.plan.json").write_text(json.dumps(quiet))
assert "captions: auto (none)" in py(SCRIPTS / "render.py", "quiet.plan.json", "--preview")
# accessible style: validates, and the caption is yellow on black in the bottom third
acc = dict(auto, caption_style="accessible", title="smoke_acc")
(T / "acc.plan.json").write_text(json.dumps(acc))
py(SCRIPTS / "render.py", "acc.plan.json", "--preview")
raw = subprocess.run([shutil.which("ffmpeg") or "ffmpeg", "-v", "error", "-ss", "1.0", "-i",
                      str(T / "rec/output/smoke_acc_short-highlight_preview.mp4"), "-vf", "scale=108:192",
                      "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
bottom = raw[len(raw) * 2 // 3:]
yellow = sum(1 for i in range(0, len(bottom) - 2, 3) if bottom[i] > 200 and bottom[i + 1] > 200 and bottom[i + 2] < 80)
assert yellow > 20, yellow

# 3. final montage, beat-synced to the click track, with OTIO export
plan = {"source": str(REC), "preset": "montage", "profile": str(T / "test_profile.json"), "title": "smoke",
        "analysis": analysis, "music": {"track": str(T / "click120.wav"), "start": 0.25}, "end_card": False,
        "clips": [{"in": 1, "out": 7}, {"in": 16, "out": 26}, {"in": 28, "out": 33}]}
(T / "montage.plan.json").write_text(json.dumps(plan))
log = py(SCRIPTS / "render.py", "montage.plan.json")
assert "beat sync" in log and "from 0.2s" in log, log
# clicks at 0.25 + 0.5k; starting the music 0.25 s in puts beats (and so every cut) on multiples of 0.5 s
cut_starts = [float(x) for x in re.findall(r"\] @\s*([\d.]+)s", log)]
assert len(cut_starts) >= 3 and all(abs(t * 2 - round(t * 2)) < 0.1 for t in cut_starts), cut_starts
out = T / "rec/output/smoke_montage.mp4"
assert probe(out)["width"] == 1920
assert not list((T / "rec/output/.clipforge_work").rglob("seg_*.mkv"))
# thumbnail baked as frame 0 (final render under 180 s): frame 0 matches the poster jpg better than frame 1 does
poster = gray("-i", out.with_suffix(".jpg"))
d0 = abs(gray("-i", out) - poster).mean()
d1 = abs(gray("-i", out, "-ss", "0.04") - poster).mean()  # output-side -ss: the next frame after the poster
assert d0 < d1, (d0, d1)
try:
    import opentimelineio as otio
    tl = otio.adapters.read_from_file(str(out.with_suffix(".otio")))
    assert len(tl.video_tracks()[0]) == 3 and len(tl.video_tracks()[0].markers) == 4, tl
except ImportError:
    print("(opentimelineio not installed: OTIO file not validated)")
print(f"smoke: all checks passed ({T})")
