"""OBS recordings: start from the filename (OBS 'FilenameFormatting', default %CCYY-%MM-%DD %hh-%mm-%ss),
else the file's creation time. Duration is estimated from modified time until the file is probed.
Chapter markers in hybrid MP4 are read by markers/obs_chapters.py."""
import re
from datetime import datetime

from cf import CFError, globbed, probe
from . import VIDEO_EXTS, local_ts, rec


def scan(cfg):
    c = cfg["sources"]["obs"]
    fmt = c.get("filename_format", "%Y-%m-%d %H-%M-%S")
    replay = c.get("replay_prefix", "Replay")
    # find the timestamp anywhere in the name (replay buffer files are "Replay 2025-07-12 22-27-54")
    pat = re.compile(re.escape(fmt).replace("%Y", r"\d{4}").replace("%m", r"\d{2}").replace("%d", r"\d{2}")
                     .replace("%H", r"\d{2}").replace("%M", r"\d{2}").replace("%S", r"\d{2}"))
    out = []
    for folder in globbed(c.get("folders", [])):
        for f in folder.iterdir():
            if f.suffix.lower() not in VIDEO_EXTS or not f.is_file():
                continue
            st = f.stat()
            m = pat.search(f.stem)
            try:
                start = local_ts(datetime.strptime(m[0], fmt))
            except (TypeError, ValueError):
                start = getattr(st, "st_birthtime", st.st_ctime)
            duration = max(0.0, st.st_mtime - start)
            if m and f.stem.startswith(replay):  # replays are named by save time: the clip ends there
                try:
                    duration = probe(f)["duration"]
                    start -= duration
                except CFError:
                    pass
            out.append(rec(f"obs:{f.name}", "obs", "recording", f, start, duration))
    return out
