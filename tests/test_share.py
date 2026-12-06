"""Self-checks for chapters / write_share / write_srt. Run: py -3 tests/test_share.py"""
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from render import chapters, write_share, write_srt  # noqa: E402

CLIPS = [{"src": "x.mkv", "in": 0, "out": 60}]
CREDIT = "Music: Song by Artist, ende.app (CC BY 4.0)"


def mk(*items):
    return [[(t, m) for t, m in items]]


m1 = mk((12, {"type": "kill", "label": "First blood"}), (31, {"type": "achievement", "label": "Diamonds!"}))
ch = chapters(CLIPS, [0], 60, m1, None)
assert [l for _, l in ch] == ["Intro", "First blood", "Diamonds!"], ch
assert all(abs(a - b) < 1e-6 for (a, _), b in zip(ch, [0, 12, 31])), ch

# 2. too short -> no chapters
m2 = mk((5, {"type": "kill", "label": "a"}), (15, {"type": "kill", "label": "b"}))
assert chapters(CLIPS, [0], 25, m2, None) == [], "short video should have no chapters"

# 3. labels fall back to story moments
m3 = mk((12, {"type": "kill"}), (31, {"type": "kill"}))
story = {"angle": "a", "hook": "h", "moments": ["Ambush", "Escape"], "outro": "o"}
ch3 = chapters(CLIPS, [0], 60, m3, story)
assert [l for _, l in ch3] == ["Intro", "Ambush", "Escape"], ch3

with tempfile.TemporaryDirectory() as d:
    tmp = Path(d)
    out = tmp / "v.mp4"
    out.touch()
    (tmp / "v.jpg").touch()
    plan = {"share": {"titles": ["A", "B", "C"], "description": "Desc.",
                      "hashtags": ["minecraft", "pvp", "shorts", "gaming"], "post": "p", "tiktok": "t"}}

    # 4. full share file
    p = write_share(out, plan, ch, CREDIT)
    assert p.name == "v.share.md" and p.exists(), p
    txt = p.read_text(encoding="utf-8")
    for h in ("## Titles", "## Description", "## Hashtags", "## Post", "## TikTok/Reels caption", "## Files"):
        assert h in txt, f"missing {h}"
    desc = txt.split("## Description")[1].split("## Hashtags")[0]
    for s in (CREDIT, "0:00 Intro", "0:12 First blood", "#minecraft", "#pvp", "#shorts"):
        assert s in desc, f"description missing {s!r}"
    files = txt.split("## Files")[1]
    assert "v.mp4" in files and "v.jpg" in files and "v.srt" not in files, files

    post = txt.split("## Post")[1].split("## TikTok/Reels caption")[0]
    tik = txt.split("## TikTok/Reels caption")[1].split("## Files")[0]
    assert CREDIT in post and CREDIT in tik, "credit missing from Post/TikTok"
    nt = write_share(out, plan, ch, None).read_text(encoding="utf-8")
    for sec in (nt.split("## Post")[1].split("## TikTok/Reels caption")[0], nt.split("## TikTok/Reels caption")[1].split("## Files")[0]):
        assert "Music:" not in sec, sec

    # 5. no share block
    out2 = tmp / "w.mp4"
    out2.touch()
    txt = write_share(out2, {}, ch, CREDIT).read_text(encoding="utf-8").lower()
    for s in ("## description", "chapters:", CREDIT.lower(), "## files"):
        assert s in txt, f"missing {s!r}"
    assert "not written" in txt or "weren't written" in txt, "missing not-written note"

    # 6. srt
    srt = tmp / "v.srt"
    write_srt([{"text": "hello there", "start": 0.5, "end": 1.75},
               {"text": "two\nlines", "start": 2.0, "end": 3.0}], srt)
    blocks = [b.split("\n") for b in srt.read_text(encoding="utf-8").strip().split("\n\n")]
    assert len(blocks) == 2, blocks
    pat = re.compile(r"\d\d:\d\d:\d\d,\d\d\d --> \d\d:\d\d:\d\d,\d\d\d")
    for k, b in enumerate(blocks):
        assert b[0] == str(k + 1), b
        assert pat.fullmatch(b[1]), b
    assert blocks[0][1] == "00:00:00,500 --> 00:00:01,750", blocks[0][1]
    starts = [b[1].split(" --> ")[0] for b in blocks]
    assert starts == sorted(set(starts)), starts

print("share: all checks passed")
