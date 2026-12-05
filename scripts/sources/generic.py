"""Any video file: start = file modified time - duration (the file is finished writing when recording stops)."""
from pathlib import Path

from cf import CFError, probe
from . import rec


def from_path(path):
    p = Path(path)
    if not p.is_file():
        raise CFError(f"file not found: {p}")
    dur = probe(p)["duration"]
    return rec(f"file:{p.name}", "generic", "file", p, p.stat().st_mtime - dur, dur)
