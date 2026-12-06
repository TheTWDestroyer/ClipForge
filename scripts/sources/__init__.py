"""Footage sources. Each module exposes scan(cfg) -> [recording]; steam also prepare(rec, work) -> mp4.

A recording is a dict:
  id, source (obs|steam|nvidia|generic), kind, path (playable file, None until prepared),
  start (UTC epoch seconds of the first frame), duration (s, may be an estimate until probed),
  game (str or ""), markers (source-provided markers, time_s relative to start), extra (source data)
"""
import time
from datetime import datetime
from pathlib import Path

from cf import CFError, expand, load_config, probe

VIDEO_EXTS = {".mkv", ".mp4", ".mov", ".flv", ".ts", ".m4v", ".webm", ".avi"}


def rec(id, source, kind, path, start, duration, game="", markers=None, **extra):
    return {"id": id, "source": source, "kind": kind, "path": str(path) if path else None, "start": start,
            "duration": duration, "game": game, "markers": markers or [], "extra": extra}


def local_ts(dt):
    """Naive local datetime -> UTC epoch."""
    return dt.timestamp()


def iso(epoch):
    return datetime.fromtimestamp(epoch).strftime("%Y-%m-%d %H:%M:%S")


def scan_all(cfg=None, only=None):
    """All recordings from enabled sources, newest first. Steam runs first so it can claim its exported MP4s."""
    from . import nvidia, obs, steam
    cfg = cfg or load_config()
    out, claimed = [], set()
    for name, mod in (("steam", steam), ("obs", obs), ("nvidia", nvidia)):
        sc = cfg["sources"].get(name, {})
        if not sc.get("enabled", True) or (only and name not in only):
            continue
        for r in mod.scan(cfg):
            key = str(Path(r["path"]).resolve()).lower() if r["path"] else r["id"]
            if key not in claimed:
                claimed.add(key)
                out.append(r)
    return sorted(out, key=lambda r: r["start"], reverse=True)


def identify(path, cfg=None, recs=None):
    """Recording for a file path: a known source if it matches, else a generic one."""
    from . import generic
    want = str(Path(path).resolve()).lower()
    for r in recs if recs is not None else scan_all(cfg):
        if r["path"] and str(Path(r["path"]).resolve()).lower() == want:
            return r
    return generic.from_path(path)


def prepare(r, cfg=None):
    """Make sure the recording has a playable file and an exact duration."""
    if r["source"] == "steam" and not r["path"]:
        from . import steam
        r["path"] = str(steam.prepare(r, expand((cfg or load_config()).get("work_dir", "~/.clipforge/work"))))
    if not r["path"] or not Path(r["path"]).is_file():
        raise CFError(f"no playable file for recording {r['id']}")
    r["duration"] = probe(r["path"])["duration"]
    if r["extra"].get("replay"):  # OBS replay: named by save time, the clip ends there
        r["start"] = r["extra"]["saved"] - r["duration"]
    if r["source"] == "nvidia":  # markers were built from the estimated duration
        from . import nvidia
        r["markers"] = nvidia.clip_markers(r["duration"], r["extra"].get("event"))
    return r


def overlaps(a, b):
    return a["start"] < b["start"] + (b["duration"] or 0) and b["start"] < a["start"] + (a["duration"] or 0)


def now():
    return time.time()
