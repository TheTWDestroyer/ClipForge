"""OBS chapter markers (Hybrid MP4/MOV recordings, 'Add Chapter Marker' hotkey) -> manual markers."""
import json
from pathlib import Path

from cf import run
from . import mk


def collect(rec, cfg, profile):
    if not rec.get("path") or not Path(rec["path"]).is_file():
        return []
    out = run(["ffprobe", "-v", "error", "-show_chapters", "-of", "json", rec["path"]]).stdout
    chapters = json.loads(out).get("chapters", [])
    # OBS writes an automatic first chapter at 0 ("Start"); keep user chapters only
    return [mk(float(c["start_time"]), "manual", c.get("tags", {}).get("title") or "chapter", "obs_chapters", 1.0, 3)
            for c in chapters if float(c["start_time"]) > 0.5]
