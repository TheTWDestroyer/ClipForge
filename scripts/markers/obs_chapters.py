"""OBS chapter markers (Hybrid MP4/MOV recordings, 'Add Chapter Marker' hotkey) -> manual markers.
Chapters named "Kill: ..." etc. (from obs/clipforge_obs.py) keep their type."""
import json
from pathlib import Path

from cf import run
from . import TYPES, mk


def collect(rec, cfg, profile):
    if not rec.get("path") or not Path(rec["path"]).is_file():
        return []
    out = run(["ffprobe", "-v", "error", "-show_chapters", "-of", "json", rec["path"]]).stdout
    chapters = json.loads(out).get("chapters", [])
    # OBS writes an automatic first chapter at 0 ("Start"); keep user chapters only
    out = []
    for c in chapters:
        if float(c["start_time"]) <= 0.5:
            continue
        title = c.get("tags", {}).get("title") or "chapter"
        typ, _, label = title.partition(": ")
        typ = typ.lower()
        if typ not in TYPES or not label:
            typ, label = "manual", title
        out.append(mk(float(c["start_time"]), typ, label, "obs_chapters", 1.0, 3 if typ == "manual" else 2))
    return out
