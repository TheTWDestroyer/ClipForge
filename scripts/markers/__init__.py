"""Marker sources. Each module exposes collect(rec, cfg, profile) -> [marker], times relative to the recording start.

Marker (references/marker-schema.md):
  {time_s, type, label, source, confidence 0-1, priority 1-3, end_s?}
  type: kill | death | achievement | manual | highlight | chat | custom
"""
import importlib

TYPES = ("kill", "death", "achievement", "manual", "highlight", "chat", "custom")
# seconds before / after a marker when building a clip; profiles override via marker_rules.rolls
DEFAULT_ROLLS = {"kill": [4, 2], "death": [5, 1], "achievement": [2, 3], "manual": [5, 3], "highlight": [0, 0],
                 "chat": [1, 3], "custom": [3, 3]}
DEFAULT_SOURCES = ["hotkey_log", "obs_chapters", "steam_timeline", "overlap"]


def mk(time_s, type, label, source, confidence, priority=1, end_s=None):
    assert type in TYPES, type
    m = {"time_s": round(float(time_s), 2), "type": type, "label": label, "source": source,
         "confidence": round(confidence, 2), "priority": priority}
    if end_s is not None:
        m["end_s"] = round(float(end_s), 2)
    return m


def in_window(rec, epoch):
    """Recording-relative seconds for a wall-clock epoch, or None when outside the recording."""
    t = epoch - rec["start"]
    return t if 0 <= t <= rec["duration"] else None


def overlap_markers(rec, recs):
    """Other recordings (NVIDIA / Steam clips) saved during this one become highlight markers."""
    out = []
    for o in recs or []:
        if o["id"] == rec["id"] or o["kind"] == "recording" or o["kind"] == "background":
            continue
        a, b = o["start"] - rec["start"], o["start"] + (o["duration"] or 0) - rec["start"]
        if b > 0 and a < rec["duration"]:
            ev = o["extra"].get("event")
            out.append(mk(max(0, a), "highlight", f"{o['source']} clip saved{' - ' + ev if ev else ''}", o["source"],
                          0.8, 2, min(b, rec["duration"])))
            for m in o["markers"]:
                if m["type"] != "highlight" and 0 <= a + m["time_s"] <= rec["duration"]:
                    out.append(dict(m, time_s=round(a + m["time_s"], 2)))
    return out


def merge(markers, window=3.0):
    """Sort, then collapse same-type point markers within `window` s; the higher-confidence one wins."""
    out = []
    for m in sorted(markers, key=lambda m: m["time_s"]):
        prev = next((p for p in reversed(out) if m["time_s"] - p["time_s"] <= window and p["type"] == m["type"]
                     and "end_s" not in p and "end_s" not in m), None)
        if prev is None:
            out.append(dict(m, sources=[m["source"]]))
            continue
        if (m["confidence"], m["priority"]) > (prev["confidence"], prev["priority"]):
            srcs = prev["sources"]
            prev.clear()
            prev.update(m, sources=srcs)
        if m["source"] not in prev["sources"]:
            prev["sources"].append(m["source"])
        prev["priority"] = max(prev["priority"], m["priority"])
    return out


def collect_all(rec, cfg, profile, recs=None, log=print):
    names = profile.get("marker_sources", DEFAULT_SOURCES)
    found = list(rec.get("markers") or [])
    for name in names:
        if name == "overlap":
            found += overlap_markers(rec, recs)
            continue
        try:
            mod = importlib.import_module(f"markers.{name}")
            got = mod.collect(rec, cfg, profile)
        except ImportError as e:
            log(f"warning: marker source {name} unavailable ({e})")
            continue
        log(f"markers: {name}: {len(got)}")
        found += got
    return merge(found)


def rolls(profile):
    r = dict(DEFAULT_ROLLS)
    r.update(profile.get("marker_rules", {}).get("rolls", {}))
    return r
