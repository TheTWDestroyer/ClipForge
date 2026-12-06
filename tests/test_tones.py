"""Self-checks for tones. Run: py -3 tests/test_tones.py"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from cf import CFError  # noqa: E402
from render import settings_for, text_filter  # noqa: E402

s = settings_for({"preset": "showcase", "tone": "cinematic"})
assert s["transition"] == {"type": "fadeblack", "duration": 0.8}
assert s["color"] == "cinematic"
assert s["sfx_roles"] == ["rise", "impact"]

# plan settings win over tone
assert settings_for({"preset": "showcase", "tone": "cinematic",
                     "settings": {"color": "none"}})["color"] == "none"

# no tone leaves the preset unchanged
assert settings_for({"preset": "showcase"})["transition"]["type"] == "fade"

# unknown tone lists the valid ones
try:
    settings_for({"preset": "showcase", "tone": "nope"})
    raise AssertionError("expected CFError")
except CFError as e:
    assert "hype" in str(e) and "deadpan" in str(e), str(e)

# caption case
work = Path(tempfile.mkdtemp())
s = settings_for({"preset": "short-highlight", "tone": "deadpan"})
text_filter({"text": "Big WIN Here", "style": "caption"}, s, 1080, 1920, work, 0)
assert (work / "txt_0.txt").read_text(encoding="utf-8") == "big win here"

s = settings_for({"preset": "short-highlight", "tone": "hype"})
text_filter({"text": "Big WIN Here", "style": "caption"}, s, 1080, 1920, work, 1)
assert (work / "txt_1.txt").read_text(encoding="utf-8") == "BIG WIN HERE"

s = settings_for({"preset": "short-highlight"})
s["profile"] = dict(s["profile"], caption_style={"uppercase": True})
text_filter({"text": "Big WIN Here", "style": "caption"}, s, 1080, 1920, work, 2)
assert (work / "txt_2.txt").read_text(encoding="utf-8") == "BIG WIN HERE"

# tone caption_style must not leak into the cached profile
assert settings_for({"preset": "short-highlight"})["profile"].get("caption_style", {}).get("case") is None

print("tones: all checks passed")
