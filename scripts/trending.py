"""What's trending on YouTube Gaming right now: durations, title patterns, tags. Needs a free YouTube Data API key.

  py -3 trending.py                        # most popular gaming videos in your region (1 quota unit)
  py -3 trending.py --query "minecraft"    # top videos of the last 14 days for a search (101 units)
  py -3 trending.py --json                 # the summary as JSON
"""
import argparse
import json
import os
import re
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cf import CONFIG_FILE, CFError, load_config, main_guard  # noqa: E402

API = "https://www.googleapis.com/youtube/v3/"
CACHE_DIR = Path.home() / ".clipforge" / "trending"
CACHE_HOURS = 6
GET_KEY = ("YouTube lookups need a free key: 1) open https://console.cloud.google.com and create a project, "
           "2) enable \"YouTube Data API v3\", 3) Credentials > Create credentials > API key. "
           f"Then set the YOUTUBE_API_KEY environment variable or youtube.api_key in {CONFIG_FILE}.")
STOPWORDS = set("the a an and or of to in on for with is it i my me you your we this that at by from be are was "
                "vs so but not how what why when who all get got just".split())


def get_key(cfg):
    key = os.environ.get("YOUTUBE_API_KEY") or (cfg.get("youtube") or {}).get("api_key")
    if not key:
        raise CFError(GET_KEY)
    return key


def call(endpoint, params, key, opener):
    url = API + endpoint + "?" + urllib.parse.urlencode({**params, "key": key})
    try:
        with opener(url, timeout=20) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            reason = json.loads(e.read())["error"]["errors"][0]["reason"]
        except Exception:
            reason = ""
        if reason in ("keyInvalid", "keyExpired") or (e.code == 400 and "key" in reason.lower()):
            raise CFError("YouTube rejected the API key. Check YOUTUBE_API_KEY / youtube.api_key (copy it again from "
                          "the Google Cloud console > Credentials).") from None
        if reason in ("quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded"):
            raise CFError("The free daily quota for your YouTube API key is used up. It resets at midnight Pacific "
                          "time; plain trending lookups (no --query) cost 100x less.") from None
        if reason == "accessNotConfigured":
            raise CFError("YouTube Data API v3 isn't enabled for your key's project. Enable it in the Google Cloud "
                          "console (APIs & Services > Library).") from None
        raise CFError(f"YouTube returned HTTP {e.code}{' (' + reason + ')' if reason else ''}. Try again later.") from None
    except (urllib.error.URLError, OSError):
        raise CFError("Couldn't reach YouTube: no internet connection (or a firewall blocks googleapis.com).") from None


def seconds(iso):
    """ISO-8601 duration like PT1H2M3S -> seconds."""
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    d, h, mi, s = (int(x or 0) for x in m.groups()) if m else (0, 0, 0, 0)
    return d * 86400 + h * 3600 + mi * 60 + s


def fetch(region, query, key, max_results=50, opener=urllib.request.urlopen):
    base = {"part": "snippet,contentDetails,statistics", "maxResults": max_results}
    if query:
        after = (datetime.now(timezone.utc) - timedelta(days=14)).strftime("%Y-%m-%dT%H:%M:%SZ")
        found = call("search", {"part": "id", "type": "video", "order": "viewCount", "publishedAfter": after,
                                "q": query, "maxResults": max_results, "regionCode": region}, key, opener)
        ids = [i["id"]["videoId"] for i in found.get("items", []) if i.get("id", {}).get("videoId")]
        if not ids:
            return []
        data = call("videos", {**base, "id": ",".join(ids)}, key, opener)
    else:
        data = call("videos", {**base, "chart": "mostPopular", "videoCategoryId": 20, "regionCode": region}, key, opener)
    out = []
    for v in data.get("items", []):
        sn, st = v.get("snippet", {}), v.get("statistics", {})
        dur = seconds(v.get("contentDetails", {}).get("duration"))
        out.append({"id": v["id"], "title": sn.get("title", ""), "channel": sn.get("channelTitle", ""),
                    "published": sn.get("publishedAt", ""), "duration_s": dur, "views": int(st.get("viewCount", 0)),
                    "likes": int(st.get("likeCount", 0)), "comments": int(st.get("commentCount", 0)),
                    "tags": sn.get("tags", []), "thumbnail": (sn.get("thumbnails", {}).get("high") or {}).get("url", ""),
                    "is_short": dur <= 180})
    return out


def has_emoji(t):
    return any(ord(ch) >= 0x1F000 or 0x2600 <= ord(ch) <= 0x27BF for ch in t)


def summarize(items):
    n = len(items) or 1
    share = lambda f: round(sum(1 for i in items if f(i)) / n, 2)  # noqa: E731
    med = lambda xs: statistics.median(xs) if xs else 0  # noqa: E731
    buckets = {"<1m": (0, 60), "1-3m": (60, 181), "3-10m": (181, 600), "10-20m": (600, 1200), ">20m": (1200, 1e9)}
    now = datetime.now(timezone.utc)

    def per_day(i):
        try:
            age = (now - datetime.fromisoformat(i["published"].replace("Z", "+00:00"))).total_seconds() / 86400
        except ValueError:
            age = 1
        return i["views"] / max(age, 1)
    words = Counter(w for i in items for w in re.findall(r"[a-z0-9']+", i["title"].lower())
                    if w not in STOPWORDS and len(w) > 1)
    titles = [i["title"] for i in items]
    return {
        "count": len(items),
        "median_duration_s": med([i["duration_s"] for i in items]),
        "short_share": share(lambda i: i["is_short"]),
        "median_views": med([i["views"] for i in items]),
        "duration_buckets": {k: sum(1 for i in items if a <= i["duration_s"] < b) for k, (a, b) in buckets.items()},
        "title": {
            "median_length": med([len(t) for t in titles]),
            "caps_share": share(lambda i: any(len(w) > 1 and w.isalpha() and w.isupper() for w in i["title"].split())),
            "has_number_share": share(lambda i: re.search(r"\d", i["title"])),
            "has_emoji_share": share(lambda i: has_emoji(i["title"])),
            "question_share": share(lambda i: "?" in i["title"]),
            "top_words": words.most_common(10),
        },
        "top_tags": Counter(t.lower() for i in items for t in i["tags"]).most_common(10),
        "examples": [{k: i[k] for k in ("title", "channel", "views", "duration_s")}
                     for i in sorted(items, key=per_day, reverse=True)[:5]],
    }


def report(s, region, query):
    t = s["title"]
    mmss = lambda x: f"{int(x) // 60}:{int(x) % 60:02d}"  # noqa: E731
    lines = [f"Trending {'for ' + repr(query) if query else 'gaming'} ({region}), {s['count']} videos",
             f"  median length {mmss(s['median_duration_s'])}, shorts {s['short_share']:.0%}, "
             f"median views {s['median_views']:,.0f}",
             "  lengths: " + ", ".join(f"{k} {v}" for k, v in s["duration_buckets"].items()),
             f"  titles: ~{t['median_length']:.0f} chars, CAPS word {t['caps_share']:.0%}, number {t['has_number_share']:.0%}, "
             f"question {t['question_share']:.0%}, emoji {t['has_emoji_share']:.0%}",
             "  top words: " + ", ".join(w for w, _ in t["top_words"]),
             "  top tags: " + ", ".join(w for w, _ in s["top_tags"]),
             "  fastest growing:"]
    lines += [f"    {mmss(e['duration_s'])}  {e['views']:>12,}  {e['title']}  ({e['channel']})" for e in s["examples"]]
    lines.append("Trends are a guide, not a guarantee of views.")
    return "\n".join(lines)


def main():
    cfg = load_config()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--region", default=(cfg.get("youtube") or {}).get("region") or "US")
    ap.add_argument("--query")
    ap.add_argument("--max", type=int, default=50)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--refresh", action="store_true", help="ignore the 6 h cache")
    a = ap.parse_args()
    # the cache holds results only, never the key
    cache = CACHE_DIR / f"{a.region}_{re.sub(r'[^a-z0-9]+', '-', (a.query or 'gaming').lower())}_{a.max}.json"
    if not a.refresh and cache.is_file() and time.time() - cache.stat().st_mtime < CACHE_HOURS * 3600:
        items = json.loads(cache.read_text(encoding="utf-8"))
    else:
        items = fetch(a.region, a.query, get_key(cfg), a.max)
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(items), encoding="utf-8")
    s = summarize(items)
    print(json.dumps(s, indent=2, ensure_ascii=False) if a.json else report(s, a.region, a.query))


if __name__ == "__main__":
    main_guard(main)
