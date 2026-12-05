"""Steam Timeline events -> markers.

timeline_*.json: {"daterecorded": UTC epoch of time 0, "entries": [{"time": ms, "type": ..., ...}], "endtime": ms}.
'usermarker' entries are your manual markers (Ctrl+F12 by default) -> must-include 'manual'.
Game-added events (Timeline API: title/description/icon/priority/duration) are mapped by keywords. Only
usermarker entries were present in the sample folder this was written against, so event field names are read
defensively. Steam writes the JSON when the game session ends; a running session's events are not readable yet.
"""
import json
import re

from cf import expand
from . import in_window, mk

KEYWORDS = [("death", "death"), ("died", "death"), ("killed by", "death"), ("kill", "kill"), ("elimin", "kill"),
            ("knock", "kill"), ("achiev", "achievement"), ("trophy", "achievement"), ("victory", "achievement"),
            ("win", "achievement"), ("level up", "achievement"), ("objective", "achievement")]


def event_type(e):
    text = " ".join(str(e.get(k, "")) for k in ("title", "description", "icon", "type")).lower()
    return next((t for k, t in KEYWORDS if k in text), "custom")


def collect(rec, cfg, profile):
    folder = cfg["sources"].get("steam", {}).get("folder")
    root = expand(folder) if folder else None
    files = {f.name: f for f in root.glob("**/timelines/timeline_*.json")} if root and root.is_dir() else {}
    out = []
    for f in files.values():
        try:
            data = json.loads(re.sub(r",\s*([\]}])", r"\1", f.read_text(encoding="utf-8", errors="replace")))
        except json.JSONDecodeError:
            continue
        base = float(data.get("daterecorded", 0))
        if base > rec["start"] + rec["duration"] or base + float(data.get("endtime", 0)) / 1000 < rec["start"]:
            continue
        for e in data.get("entries", []):
            t = in_window(rec, base + float(e.get("time", 0)) / 1000)
            if t is None:
                continue
            if e.get("type") == "usermarker":
                out.append(mk(t, "manual", e.get("title") or "Steam marker", "steam_timeline", 1.0, 3))
            else:
                prio = int(e.get("priority", 1) or 1)
                end = t + float(e["duration"]) / 1000 if e.get("duration") else None
                out.append(mk(t, event_type(e), e.get("title") or e.get("description") or e.get("type", "event"),
                              "steam_timeline", 0.9, min(3, max(1, prio)), end))
    return out
