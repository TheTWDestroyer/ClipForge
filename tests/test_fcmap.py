"""fcmap.commands(): ClipForge edit -> FilmCraft command steps (no FilmCraft needed).

Run: py -3 tests/test_fcmap.py   (needs ffmpeg)
"""
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
T = Path(tempfile.mkdtemp(prefix="clipforge_fcmap_"))
(T / "nomusic").mkdir()
(T / "config.json").write_text(json.dumps({"work_dir": str(T / "work")}))
os.environ.update(CLIPFORGE_CONFIG=str(T / "config.json"), CLIPFORGE_MUSIC=str(T / "nomusic"))
import fcmap  # noqa: E402
import render  # noqa: E402
from cf import run  # noqa: E402

REC = T / "rec.mkv"
run(["ffmpeg", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=30", "-f", "lavfi", "-i", "sine=f=220:d=30",
     "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", REC])


def build(extra):
    plan = {"source": str(REC), "preset": "showcase", "profile": "default", "title": "fc", "music": False,
            "format": "youtube", "captions": "none", "end_card": False, "sfx": False,
            "settings": {"fit": "crop", "color": "vivid", "transition": {"type": "cut"}},
            "clips": [{"in": 1, "out": 5}, {"in": 10, "out": 18, "speed": 2, "zoom": [1.0, 1.2], "transition": "fade"},
                      {"card": {"text": "The End"}, "duration": 2}], **extra}
    path = T / "fc.plan.json"
    path.write_text(json.dumps(plan))
    p = render.prepare(path)
    starts, total = render.timeline(p["clips"], [render.clip_len(c) for c in p["clips"]], p["s"])
    work = T / "work"
    work.mkdir(exist_ok=True)
    m = render.media(p, starts, total, work)
    return p, m, starts, total


p, m, starts, total = build({})
steps, unmapped = fcmap.commands(p, m, starts, total, fonts={"Arial"})
ids = [st["id"] for st in steps]
assert ids[:3] == ["file.newProject", "file.import", "file.newSequence"], ids[:5]
seq = steps[2]["params"]
assert (seq["width"], seq["height"]) == (1920, 1080), seq
place = [st for st in steps if st["id"] == "timeline.place"]
assert place[0]["params"]["sourceIn"] == {"seconds": 1} and place[0]["params"]["seconds"] == 0, place[0]
assert any(st["id"] == "clip.speedDuration" and st["params"]["speed"] == 200 for st in steps)
scale = [st for st in steps if st["id"] == "effects.setParam" and st["params"]["param"] == "scale"]
assert scale[0]["params"]["value"] == 150, scale[0]  # 1280x720 filling 1920x1080
assert any(st["params"].get("keyframe") and st["params"]["value"] == 180 for st in scale), scale  # 150 x zoom 1.2
assert any(st["id"] == "sequence.applyVideoTransition" and st["params"]["effect"] == "cross_dissolve" for st in steps)
assert any(st["id"] == "file.newColorMatte" for st in steps)
assert any(st["id"] == "effects.apply" and st["params"]["effect"] == "lumetri" for st in steps)
assert set(fcmap.GRADE_LUMETRI) >= set(render.GRADES)
assert set(fcmap.TRANSITIONS) >= render.XFADES - {"cut"}
# every reference points at an earlier step's name
names = set()
for st in steps:
    for ref in __import__("re").findall(r'"\$": "(\w+)', json.dumps(st["params"])):
        assert ref in names, (st, ref)
    names.add(st.get("as"))

# blur fit: a blurred fill copy under a fitted copy
p, m, starts, total = build({"settings": {"fit": "blur", "color": "none", "transition": {"type": "cut"}}})
steps, _ = fcmap.commands(p, m, starts, total, fonts=set())
first = [st for st in steps if st["id"] == "timeline.place"][:2]
assert [st["params"]["track"] for st in first] == ["V1", "V2"], first
assert any(st["id"] == "effects.apply" and st["params"]["effect"] == "gaussian_blur" for st in steps)

# text, captions, audio (Task 4)
BED = T / "bed.wav"
run(["ffmpeg", "-f", "lavfi", "-i", "sine=f=330:d=20", BED])
p, m, starts, total = build({
    "music": {"track": str(BED)}, "captions": "narration", "sfx": [{"role": "impact", "t": 1.0}],
    "overlays": [{"text": "Wait for it...", "style": "hook", "start": 0, "end": 2},
                 {"text": "KILL", "style": "callout", "start": 2.5, "end": 4}],
    "narration": [{"text": "First line here.", "start": 0.3}, {"text": "Second line now.", "start": 4.0}]})
steps, unmapped = fcmap.commands(p, m, starts, total, fonts={"Impact", "Arial"})
txt = [st for st in steps if st["id"] == "graphics.newText"]
assert [t["params"]["text"] for t in txt] == ["Wait for it...", "KILL", "The End"], txt   # overlays + card text
assert txt[0]["params"]["position"][1] < 1080 * 0.2, txt[0]                              # hook at the top
look = [st for st in steps if st["id"] == "graphics.set"]
assert look[0]["params"]["props"]["font"] == "Impact" and look[1]["params"]["props"].get("background"), look[:2]
assert sum(st["id"] == "captions.add" for st in steps) == 2, [st for st in steps if st["id"] == "captions.add"]
assert any(st["id"] == "captions.setStyle" and st["params"]["background"] is False for st in steps)  # no box, like render
cues = [st["params"] for st in steps if st["id"] == "captions.add"]
fps = p["s"]["fps"]
for c in cues:  # whole frames, so abutting cues never overlap after FilmCraft's frame snapping
    assert abs(c["seconds"] * fps - round(c["seconds"] * fps)) < 1e-6 and abs(c["durationSeconds"] * fps - round(c["durationSeconds"] * fps)) < 1e-6, c
assert all(a["seconds"] + a["durationSeconds"] <= b["seconds"] + 1e-9 for a, b in zip(cues, cues[1:])), cues
audio_only = [st for st in steps if st["id"] == "timeline.place" and st["params"].get("video") is False]
assert len(audio_only) == 4, audio_only                                                   # 2 narration + bed + sfx
assert not unmapped, unmapped
steps2, unmapped2 = fcmap.commands(p, m, starts, total, fonts=set())
assert any("not installed: used Arial Bold" in u for u in unmapped2), unmapped2
assert fcmap.font_face(render.find_font("title"))[0] == "Impact"
print("fcmap: all checks passed")
