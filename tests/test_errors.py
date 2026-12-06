"""Self-checks for plain-English errors. Run: py -3 tests/test_errors.py"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import cf  # noqa: E402

assert "disk is full" in cf.explain("...No space left on device")
assert "isn't a video ClipForge can read" in cf.explain("moov atom not found\nInvalid data found when processing input")
assert "being used by another program" in cf.explain("Permission denied")
assert "font" in cf.explain("Cannot find a valid font for the family")
assert cf.explain("some unknown failure") is None

tmp = Path(tempfile.mkdtemp())
cf.ERROR_LOG = tmp / "last_error.log"


def boom():
    raise ValueError("boom")


def stop():
    raise KeyboardInterrupt


try:
    cf.main_guard(boom)
    raise AssertionError("expected SystemExit")
except SystemExit as e:
    assert str(cf.ERROR_LOG) in str(e) and "ValueError" in str(e), str(e)
assert "Traceback" in cf.ERROR_LOG.read_text(encoding="utf-8")

try:
    cf.main_guard(stop)
    raise AssertionError("expected SystemExit")
except SystemExit as e:
    assert "stopped" in str(e), str(e)

# run() turns known ffmpeg failures into a plain sentence plus the raw tail
try:
    cf.run(["ffmpeg", "-i", str(tmp / "nope.mp4"), str(tmp / "out.mp4")])
    raise AssertionError("expected CFError")
except cf.CFError as e:
    assert "(details:" in str(e), str(e)

print("test_errors: all checks passed")


# profile font files resolve relative to the profile, like logos
pdir = tmp / "profiles"
(pdir / "assets/fonts").mkdir(parents=True)
(pdir / "assets/fonts/X.ttf").write_bytes(b"")
(pdir / "g.json").write_text('{"fonts": {"title": "assets/fonts/X.ttf", "body": "body"}}', encoding="utf-8")
f = cf.load_profile(str(pdir / "g.json"))["fonts"]
assert f["title"] == str((pdir / "assets/fonts/X.ttf").resolve()) and f["body"] == "body", f
print("profile fonts ok")
assert Path(cf.find_font(str(pdir / "assets/fonts/Missing.ttf"))).name.lower() == "arialbd.ttf" or sys.platform != "win32"
print("missing font falls back ok")
