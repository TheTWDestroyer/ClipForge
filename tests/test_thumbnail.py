"""Self-checks for pick_thumbnail_time. Run: py -3 tests/test_thumbnail.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import tempfile  # noqa: E402
from render import bakes, latest, pick_thumbnail_time  # noqa: E402

CUT = {"type": "cut", "duration": 0}
CARD = {"card": {"text": "T"}, "duration": 2}

# card 0-2, clip1 2.0-7.0, clip2 6.5-12.5 with a 0.5 s fade into it (6.5-7.0)
clips = [CARD, {"src": "x.mkv", "in": 10, "out": 15}, {"src": "x.mkv", "in": 0, "out": 6}]
starts, durs = [0, 2.0, 6.5], [2, 5, 6]
trans = [CUT, CUT, {"type": "fade", "duration": 0.5}]
none = [[], [], []]

# 1. kill marker -> marker time + 0.4, no warning
marks = [[], [], [(1.5, {"type": "kill", "label": "Steve slain", "time_s": 20.0})]]
t, w = pick_thumbnail_time(clips, starts, durs, trans, marks)
assert abs(t - 8.4) < 1e-6 and w is None, f"marker pick: {t}, {w}"

# 2. explicit time inside the fade is moved out with a warning
t, w = pick_thumbnail_time(clips, starts, durs, trans, none, at=6.7)
assert not (6.5 - 1e-6 < t < 7.0 + 1e-6), f"still inside fade: {t}"
assert abs(t - 6.7) < 1.0, f"moved too far: {t}"
assert isinstance(w, str) and w, f"expected warning, got {w!r}"

# 3. explicit time inside the card is moved out with a warning
t, w = pick_thumbnail_time(clips, starts, durs, trans, none, at=1.0)
assert t >= 2.3 - 1e-6, f"still in card: {t}"
assert isinstance(w, str) and w, f"expected warning, got {w!r}"

# 4. no safe zone anywhere -> middle of the longest source clip
c4 = [CARD, {"src": "x.mkv", "in": 0, "out": 0.4}, CARD]
t, w = pick_thumbnail_time(c4, [0, 2.0, 2.4], [2, 0.4, 2], [CUT] * 3, [[], [], []])
assert abs(t - 2.2) < 1e-6 and w is None, f"short clip middle: {t}, {w}"

# 5. no markers -> middle of the longest clip
c5 = [{"src": "x.mkv", "in": 0, "out": 3}, {"src": "x.mkv", "in": 0, "out": 8}]
t, w = pick_thumbnail_time(c5, [0, 3], [3, 8], [CUT, CUT], [[], []])
assert abs(t - 7.0) < 1e-6 and w is None, f"longest middle: {t}, {w}"

# 6. bake: by default only up to 180 s (Review Focus 4); explicit bake wins
assert bakes({}, 60) and not bakes({}, 200) and bakes({"bake": True}, 1200) and not bakes({"bake": False}, 30)

# 7. latest: newest unique() sibling
with tempfile.TemporaryDirectory() as d:
    tmp = Path(d)
    for n in ("v.mp4", "v_2.mp4", "v_3.mp4", "w.mp4", "w_preview.mp4"):
        (tmp / n).touch()
    assert latest(tmp / "v.mp4") == tmp / "v_3.mp4"
    assert latest(tmp / "w.mp4") == tmp / "w.mp4"
    assert latest(tmp / "x.mp4") == tmp / "x.mp4"

print("thumbnail: all checks passed")
