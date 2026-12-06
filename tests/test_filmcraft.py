"""FilmCraft session + step runner. The real-session part runs only when FilmCraft is installed.

Run: py -3 tests/test_filmcraft.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import filmcraft  # noqa: E402
from cf import CFError, filmcraft_cli  # noqa: E402


class FakeSession:
    def __init__(self):
        self.calls, self.fail_on = [], None

    def run(self, cid, params):
        self.calls.append((cid, params))
        if cid == self.fail_on:
            raise CFError(f"FilmCraft {cid}: boom")
        return {"items": [1]} if cid == "file.import" else {"clips": [2, 3]}


r = filmcraft.resolve({"item": {"$": "src.items.0"}, "xs": [{"$": "t.clip"}]}, {"src": {"items": [7]}, "t": {"clip": 9}})
assert r == {"item": 7, "xs": [9]}, r
try:
    filmcraft.resolve({"a": {"$": "nope.x"}}, {})
    raise AssertionError("unknown reference must fail")
except CFError as e:
    assert "nope" in str(e)

steps = [{"id": "file.import", "params": {"paths": ["F:/Recording stuff/a b.mkv"]}, "as": "src"},
         {"id": "timeline.place", "params": {"item": {"$": "src.items.0"}}, "as": "v0"}]
fake = FakeSession()
res = filmcraft.run_steps(steps, fake)
assert fake.calls[0] == ("file.import", {"paths": ["F:/Recording stuff/a b.mkv"]})
assert fake.calls[1] == ("timeline.place", {"item": 1}), fake.calls
assert res["v0"] == {"clips": [2, 3]}

fake = FakeSession()
fake.fail_on = "timeline.place"
try:
    filmcraft.run_steps(steps, fake)
    raise AssertionError("a failing step must stop the run")
except CFError as e:
    assert "step 2 (timeline.place)" in str(e) and "boom" in str(e), e

cli = filmcraft_cli({})
if cli:
    with filmcraft.Session(cli) as fc:
        assert fc.run("file.newProject", {"name": "t"})["name"] == "t"
        try:
            fc.run("effects.setParam", {"clip": 999999, "effect": "motion", "param": "scale", "value": 1})
            raise AssertionError("a FilmCraft error must raise")
        except CFError as e:
            assert "effects.setParam" in str(e)
else:
    print("(FilmCraft not installed: real-session checks skipped)")
print("filmcraft: all checks passed")
