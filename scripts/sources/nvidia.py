"""NVIDIA app Instant Replay / Highlights / recordings.

Names seen: "Game - 2026-08-17 6-36-55 PM.mp4", "Game - 2026-08-17 6-36-55 PM - Death.mp4" (event in the name),
legacy ShadowPlay "Game 2024.01.02 - 13.45.12.03.DVR.mp4". The name time is the clip start (checked against the
modified time: start + duration ~= mtime). MP4 tags carry no event data, so the name suffix is the only event source.
Every clip becomes a 'highlight' marker covering it (+ an event marker when the name has one)."""
import re
from datetime import datetime

from cf import globbed
from . import VIDEO_EXTS, local_ts, rec

NEW = re.compile(r"^(?P<game>.+?) - (?P<d>\d{4}-\d{2}-\d{2}) (?P<t>\d{1,2}-\d{2}-\d{2} [AP]M)(?: - (?P<event>.+))?$")
OLD = re.compile(r"^(?P<game>.+?) (?P<d>\d{4}\.\d{2}\.\d{2}) - (?P<t>\d{2}\.\d{2}\.\d{2})\.\d+(?:\.(?P<kind>DVR))?$")
EVENT_TYPES = {"death": "death", "died": "death", "kill": "kill", "elimination": "kill", "knock": "kill",
               "victory": "achievement", "win": "achievement", "achievement": "achievement", "ace": "kill",
               "multikill": "kill", "double kill": "kill", "triple kill": "kill"}


def parse_name(stem):
    """(game, start_epoch, event or None) or None."""
    m = NEW.match(stem)
    if m:
        return m["game"], local_ts(datetime.strptime(f"{m['d']} {m['t']}", "%Y-%m-%d %I-%M-%S %p")), m["event"]
    m = OLD.match(stem)
    if m:
        return m["game"], local_ts(datetime.strptime(f"{m['d']} {m['t']}", "%Y.%m.%d %H.%M.%S")), None
    return None


def event_type(event):
    e = (event or "").lower()
    return next((t for k, t in EVENT_TYPES.items() if k in e), "highlight")


def clip_markers(dur, event):
    ms = [{"time_s": 0.0, "end_s": dur, "type": "highlight", "label": f"saved clip{' - ' + event if event else ''}",
           "source": "nvidia", "confidence": 0.8, "priority": 2}]
    if event:
        # shortcut: the exact event moment inside the clip is unknown; NVIDIA saves the moment near the end.
        ms.append({"time_s": round(dur * 0.75, 2), "type": event_type(event), "label": event, "source": "nvidia",
                   "confidence": 0.6, "priority": 2})
    return ms


def scan(cfg):
    out = []
    for folder in globbed(cfg["sources"]["nvidia"].get("folders", [])):
        for f in folder.rglob("*"):
            if f.suffix.lower() not in VIDEO_EXTS:
                continue
            parsed = parse_name(f.stem)
            if not parsed:
                continue
            game, start, event = parsed
            dur = max(0.0, f.stat().st_mtime - start)
            out.append(rec(f"nvidia:{f.name}", "nvidia", "highlight" if event or "Highlights" in f.parts else "clip",
                           f, start, dur, game, clip_markers(dur, event), event=event))
    return out
