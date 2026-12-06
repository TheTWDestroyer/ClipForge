"""prepare() + media(): the planning half of render(), shared with the FilmCraft builder.

Run: py -3 tests/test_timeline.py   (needs ffmpeg and the narration voice)
"""
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
T = Path(tempfile.mkdtemp(prefix="clipforge_timeline_"))
(T / "nomusic").mkdir()
(T / "config.json").write_text(json.dumps({"work_dir": str(T / "work")}))
os.environ.update(CLIPFORGE_CONFIG=str(T / "config.json"), CLIPFORGE_MUSIC=str(T / "nomusic"))
import render  # noqa: E402
from cf import run  # noqa: E402

REC = T / "rec.mkv"
run(["ffmpeg", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=60", "-f", "lavfi", "-i", "sine=f=220:d=60",
     "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", REC])
plan = {"source": str(REC), "preset": "short-highlight", "profile": "default", "title": "tl", "music": False,
        "captions": "narration",
        "clips": [{"in": 1, "out": 7}, {"in": 17, "out": 26}, {"in": 40, "out": 48, "transition": "fade"}],
        "overlays": [{"text": "Wait for it...", "style": "hook", "start": 0, "end": 2}],
        "narration": [{"text": "Here is a quick test of the narrator.", "start": 0.5}]}
plan_path = T / "tl.plan.json"
plan_path.write_text(json.dumps(plan))

p = render.prepare(plan_path)
assert [c.get("in") for c in p["clips"][:3]] == [1, 17, 40], p["clips"]
assert p["s"]["width"] == 1080 and p["s"]["height"] == 1920  # short-highlight
starts, total = render.timeline(p["clips"], [render.clip_len(c) for c in p["clips"]], p["s"])
work = T / "work"
work.mkdir(exist_ok=True)
m = render.media(p, starts, total, work)
assert m["narr_lines"] and all(Path(ln["wav"]).is_file() for ln in m["narr_lines"]), m["narr_lines"]
assert any(t["text"] == "Wait for it..." for t in m["texts"]), m["texts"]
assert m["subs"], "narration captions"
print("timeline: all checks passed")
