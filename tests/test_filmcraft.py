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

# a FilmCraft that crashes, prints junk or hangs must give a clear error, never a raw crash or a hang
if sys.platform == "win32":
    import tempfile
    D = Path(tempfile.mkdtemp(prefix="clipforge_fakefc_"))
    (D / "junk.bat").write_text("@echo off\necho not json\necho boom 1>&2\nexit /b 3\n")
    (D / "hang.bat").write_text("@echo off\nping -n 30 127.0.0.1 >nul\n")
    for bat, want in (("junk.bat", "boom"), ("hang.bat", "didn't answer")):
        try:
            with filmcraft.Session(D / bat, timeout=3) as fc:
                fc.run("file.newProject", {"name": "t"})
            raise AssertionError(f"{bat}: must raise")
        except CFError as e:
            assert want in str(e), (bat, e)

# one project per format, even when the plan names its output
prep = {"plan": {"output": "F:/Recording stuff/out/my edit.mp4", "preset": "montage", "format": "shorts"}}
assert filmcraft.paths(prep, "shorts")[0].name == "my edit_shorts.fcproj", filmcraft.paths(prep, "shorts")
assert filmcraft.paths(prep, None)[0].name == "my edit.fcproj"

cli = filmcraft_cli({})
if cli:
    with filmcraft.Session(cli) as fc:
        assert fc.run("file.newProject", {"name": "t"})["name"] == "t"
        try:
            fc.run("effects.setParam", {"clip": 999999, "effect": "motion", "param": "scale", "value": 1})
            raise AssertionError("a FilmCraft error must raise")
        except CFError as e:
            assert "effects.setParam" in str(e)
    # build -> refuse to overwrite hand edits -> export (Task 5)
    import json, os, subprocess, tempfile, time
    from cf import probe, run
    T = Path(tempfile.mkdtemp(prefix="clipforge_fc_"))
    (T / "nomusic").mkdir()
    (T / "config.json").write_text(json.dumps({"work_dir": str(T / "work")}))
    env = dict(os.environ, CLIPFORGE_CONFIG=str(T / "config.json"), CLIPFORGE_MUSIC=str(T / "nomusic"))
    rec = T / "rec.mkv"
    run(["ffmpeg", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=20", "-f", "lavfi", "-i", "sine=f=220:d=20",
         "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", rec])
    plan = {"source": str(rec), "preset": "short-highlight", "profile": "default", "title": "fct", "music": False,
            "captions": "narration", "clips": [{"in": 1, "out": 4}, {"in": 8, "out": 11, "transition": "fade"}],
            "overlays": [{"text": "Wait for it...", "style": "hook", "start": 0, "end": 2}],
            "narration": [{"text": "A quick narrator line.", "start": 0.3}]}
    (T / "fct.plan.json").write_text(json.dumps(plan))

    def fcpy(*args):
        return subprocess.run([sys.executable, str(ROOT / "scripts/filmcraft.py"), *args], capture_output=True, text=True,
                              env=env, cwd=T)

    assert fcpy("editable", "fct.plan.json").stdout.strip() == "no"  # setting off by default
    r = fcpy("build", "fct.plan.json", "--no-open")
    assert r.returncode == 0, r.stderr + r.stdout
    proj = T / "output" / "fct_short-highlight.fcproj"
    assert proj.is_file(), r.stdout
    assert fcpy("build", "fct.plan.json", "--no-open").returncode == 0  # untouched since the build: rebuild is fine
    later = time.time() + 5
    os.utime(proj, (later, later))  # as if saved in FilmCraft after the build
    r = fcpy("build", "fct.plan.json", "--no-open")
    assert r.returncode == 1 and "has edits newer than" in r.stderr + r.stdout, r.stderr + r.stdout
    r = fcpy("export", "fct.plan.json")
    assert r.returncode == 0, r.stderr + r.stdout
    mp4 = T / "output" / "fct_short-highlight.mp4"
    info = probe(mp4)
    assert (info["width"], info["height"]) == (1080, 1920), info
    assert abs(info["duration"] - 5.5) < 1, info["duration"]  # 3 + 3 - 0.5 fade
    assert mp4.with_suffix(".srt").is_file() and mp4.with_suffix(".share.md").is_file(), list((T / "output").iterdir())
else:
    print("(FilmCraft not installed: real-session checks skipped)")
print("filmcraft: all checks passed")
