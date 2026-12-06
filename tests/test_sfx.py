"""Self-checks for sfx event placement. Run: py -3 tests/test_sfx.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import sfx  # noqa: E402

S = {"sfx_volume": 0.6}
CUT = {"type": "cut", "duration": 0}
CLIP = {"in": 0, "out": 5}


def ev(n=2, starts=None, transitions=None, punches=(), callouts=(), overlays=(), s=S, drop_at=None):
    starts = starts if starts is not None else [i * 5.0 for i in range(n)]
    transitions = transitions if transitions is not None else [CUT] * n
    return sfx.events([CLIP] * n, starts, transitions, list(punches), list(callouts), list(overlays), s, drop_at)


def roles(r):
    return [e["role"] for e in r]


# 1. fade into clip 1 at 10.0 -> whoosh at 9.9
r = ev(starts=[0.0, 10.0], transitions=[CUT, {"type": "fade", "duration": 0.5}])
assert roles(r) == ["whoosh"], f"expected one whoosh, got {r}"
assert abs(r[0]["t"] - 9.9) < 1e-6, f"whoosh t {r[0]['t']}"
assert r[0]["volume"] == 0.6 and Path(r[0]["file"]).exists(), f"bad volume/file: {r[0]}"

# 2. punch then kill within 0.25 s -> impact only
r = ev(punches=[4.0], callouts=[{"start": 4.1, "kind": "kill"}])
assert roles(r) == ["impact"] and abs(r[0]["t"] - 4.0) < 1e-6, f"punch+kill: {r}"

# 3. kill then punch -> higher priority replaces
r = ev(punches=[4.1], callouts=[{"start": 4.0, "kind": "kill"}])
assert roles(r) == ["impact"], f"kill+punch should leave impact, got {r}"

# 4. callout/overlay mapping
r = ev(callouts=[{"start": 3.0, "kind": "death"}])
assert roles(r) == ["sting"] and r[0]["t"] == 3.0, f"death: {r}"
assert ev(callouts=[{"start": 3.0, "kind": "achievement"}]) == [], "achievement must emit nothing"
r = ev(overlays=[{"start": 7.0, "style": "step"}])
assert roles(r) == ["ui"] and r[0]["t"] == 7.0, f"step overlay: {r}"
assert ev(overlays=[{"start": 7.0, "style": "caption"}]) == [], "caption must emit nothing"

# 5. drop_at -> rise before the drop
r = ev(drop_at=12.0)
assert roles(r) == ["rise"] and r[0]["t"] < 12.0, f"rise: {r}"

# 6. sfx_roles filter
r = ev(punches=[2.0], callouts=[{"start": 20.0, "kind": "death"}], s={"sfx_volume": 0.6, "sfx_roles": ["impact"]})
assert roles(r) == ["impact"], f"role filter: {r}"

# 7. stress: thinning and no repeated files
n = 90
tr = [CUT if i % 3 else {"type": "fade", "duration": 0.2} for i in range(n)]
tr[0] = CUT
r = ev(
    n=n,
    starts=[float(i) for i in range(n)],
    transitions=tr,
    punches=[i * 0.7 for i in range(int(90 / 0.7) + 1)],
    callouts=[{"start": i * 0.1, "kind": "kill"} for i in range(901)],
)
assert r, "stress produced no events"
for a, b in zip(r, r[1:]):
    assert b["t"] - a["t"] >= 0.25 - 1e-9, f"gap too small: {a} -> {b}"
    assert a["file"] != b["file"], f"same file twice in a row: {a} -> {b}"
assert all(Path(e["file"]).exists() for e in r), "missing file in stress result"

# 8. pick
p = sfx.pick("impact", 10, seed=1)
assert len(p) == 10, f"pick length {len(p)}"
assert all(a != b for a, b in zip(p, p[1:])), f"consecutive duplicate in {p}"
assert all(Path(x).exists() for x in p), "pick returned missing file"

# 9. sorted
r = ev(punches=[9.0, 1.0], callouts=[{"start": 5.0, "kind": "death"}], overlays=[{"start": 3.0, "style": "step"}])
ts = [e["t"] for e in r]
assert ts == sorted(ts) and len(r) == 4, f"unsorted or wrong count: {r}"

print("sfx: all checks passed")
