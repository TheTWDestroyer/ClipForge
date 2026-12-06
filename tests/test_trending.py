"""Self-checks for the YouTube trending lookup (no network). Run: py -3 tests/test_trending.py"""
import io
import json
import os
import sys
import urllib.error
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
from cf import CFError  # noqa: E402
from trending import fetch, get_key, summarize  # noqa: E402


def fixture(name):
    return (HERE / "fixtures" / name).read_bytes()


def fake_opener(responses):
    urls, queue = [], list(responses)

    class Resp:
        def __init__(self, body):
            self.body = body

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return self.body

    def opener(url, timeout=None):
        urls.append(url if isinstance(url, str) else url.full_url)
        return Resp(queue.pop(0))
    opener.urls = urls
    return opener


def raising(exc):
    def opener(url, timeout=None):
        raise exc
    return opener


def http(code, reason):
    body = json.dumps({"error": {"errors": [{"reason": reason}]}}).encode()
    return urllib.error.HTTPError("https://x", code, "err", {}, io.BytesIO(body))


def fails(opener, *needles):
    try:
        fetch("US", None, "SECRETKEY123", opener=opener)
        raise AssertionError("expected CFError")
    except CFError as e:
        assert all(n in str(e) for n in needles) and "SECRETKEY123" not in str(e), str(e)


items = fetch("US", None, "SECRETKEY123", opener=fake_opener([fixture("yt_videos.json")]))
assert items[0]["duration_s"] == 754 and items[0]["is_short"] is False  # PT12M34S
assert items[1]["is_short"] is True and items[2]["duration_s"] == 180 and items[2]["is_short"] is True
s = summarize(items)
assert s["count"] == len(items) == 4 and 0 <= s["short_share"] <= 1
assert s["title"]["top_words"][0][0] not in {"the", "a", "and"}
assert s["title"]["question_share"] > 0 and s["title"]["has_emoji_share"] > 0 and s["title"]["has_number_share"] > 0

# query path: search.list first, then videos.list with the ids found
op = fake_opener([fixture("yt_search.json"), fixture("yt_videos.json")])
fetch("US", "minecraft", "SECRETKEY123", opener=op)
assert "search" in op.urls[0] and "videos" in op.urls[1] and "vid1" in op.urls[1] and "vid3" in op.urls[1], op.urls

fails(raising(http(400, "keyInvalid")), "API key")
fails(raising(http(403, "quotaExceeded")), "daily quota")
fails(raising(urllib.error.URLError("dns")), "no internet")

os.environ.pop("YOUTUBE_API_KEY", None)
try:
    get_key({"youtube": {"api_key": ""}})
    raise AssertionError("expected CFError")
except CFError as e:
    assert "free key" in str(e), str(e)
assert get_key({"youtube": {"api_key": "cfgkey"}}) == "cfgkey"
os.environ["YOUTUBE_API_KEY"] = "envkey"
assert get_key({"youtube": {"api_key": "cfgkey"}}) == "envkey"

print("test_trending: all checks passed")
