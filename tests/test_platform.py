"""Self-checks for font lookup and OS-neutral detection. Run: py -3 tests/test_platform.py"""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import cf  # noqa: E402
import setup_check  # noqa: E402
from markers import minecraft_log  # noqa: E402
from sources import obs, steam  # noqa: E402

tmp = Path(tempfile.mkdtemp())
ttf = tmp / "my.ttf"
ttf.write_bytes(b"")
assert cf.find_font(str(ttf)) == str(ttf)

fonts = tmp / "fonts"
fonts.mkdir()
(fonts / "DejaVuSans-Bold.ttf").write_bytes(b"")
cf.FONT_DIRS = [fonts]
cf.find_font.cache_clear()
assert cf.find_font("body").endswith("DejaVuSans-Bold.ttf")

empty = tmp / "empty"
empty.mkdir()
cf.FONT_DIRS = [empty]
cf.find_font.cache_clear()
try:
    cf.find_font("body")
    raise AssertionError("expected CFError")
except cf.CFError as e:
    assert "font" in str(e).lower(), str(e)
    if sys.platform.startswith("linux"):
        assert "fonts-dejavu" in str(e), str(e)
cf.find_font.cache_clear()

assert cf.PY == ("py -3" if os.name == "nt" else "python3")

# detect() on a machine with nothing installed
setup_check.HOME = setup_check.APPDATA = empty
os.environ.pop("APPDATA", None)
d = setup_check.detect()
assert d["obs"] == [] and d["nvidia"] == [] and d["mc_logs"] == [] and d["player"] == "", d
assert sys.platform == "win32" or d["steam"] == "", d  # Windows Steam is at a fixed Program Files path

# scans with folders that do not exist
cfg = {"player_name": "x", "sources": {"obs": {"folders": ["C:/nope/obs"]},
                                       "steam": {"folder": "C:/nope/steam/gamerecordings", "export_folders": ["C:/nope/v"]}},
       "markers": {"minecraft_log": {"log_dirs": ["C:/nope/logs"]}}}
assert obs.scan(cfg) == [] and steam.scan(cfg) == []
rec = {"start": 0.0, "duration": 60.0}
assert minecraft_log.collect(rec, cfg, {}) == []

import importlib.util  # noqa: E402
import tts  # noqa: E402
real = importlib.util.find_spec
try:
    importlib.util.find_spec = lambda n: None if n == "piper_tts" else real(n)
    assert tts.piper_module() == "piper"
    importlib.util.find_spec = lambda n: object() if n == "piper_tts" else real(n)
    assert tts.piper_module() == "piper_tts"
finally:
    importlib.util.find_spec = real

print("test_platform: all checks passed")
