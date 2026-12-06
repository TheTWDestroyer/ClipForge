"""Steam Game Recording.

Layout (reverse-engineered from a real gamerecordings folder, Steam client 2026):
  gamerecordings/
    gamerecording.pb                       index of timelines (protobuf)
    timelines/timeline_<appid><YYYYMMDD_HHMMSS>.json   {"daterecorded": UTC epoch, "entries": [{time ms, type...}], "endtime" ms}
    video/bg_<appid>_<YYYYMMDD_HHMMSS>/    background recording (UTC folder time), MPEG-DASH: session.mpd,
                                           init-stream{0,1}.m4s, chunk-stream{0,1}-NNNNN.m4s (3 s each); a ring
                                           buffer, so old chunks are deleted and numbering starts > 1
    clips/clip_<appid>_<YYYYMMDD_HHMMSS>/  clip.pb (field 3 = UTC start, 7 = title, 1.5.3 = duration ms),
                                           video/bg_*/ (same DASH layout, Period start = offset in that bg recording)
Exported clips are MP4s named after the clip title ("Game - 2026-07-03 12-54-05 PM.mp4"); they are matched to
clip.pb for an exact start time. Raw DASH is stitched by concatenating init + chunks (fMP4), which ffmpeg's DASH
demuxer does not do reliably for these manifests.
"""
import re
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from cf import CFError, expand, globbed, tool
from . import VIDEO_EXTS, rec

BG = re.compile(r"bg_(\d+)_(\d{8}_\d{6})$")


def pb(b):
    """Minimal protobuf decoder: {field: [values]}; nested messages decoded when they parse."""
    i, out = 0, {}

    def var():
        nonlocal i
        v = s = 0
        while True:
            c = b[i]
            i += 1
            v |= (c & 0x7F) << s
            s += 7
            if c < 0x80:
                return v
    while i < len(b):
        key = var()
        f, wt = key >> 3, key & 7
        if wt == 0:
            val = var()
        elif wt == 2:
            n = var()
            raw = b[i:i + n]
            i += n
            try:
                val = raw.decode("utf-8") if raw.isascii() and raw.decode().isprintable() else pb(raw)
            except (ValueError, IndexError, UnicodeDecodeError):
                val = raw
        elif wt in (1, 5):
            val = b[i:i + (8 if wt == 1 else 4)]
            i += 8 if wt == 1 else 4
        else:
            raise ValueError(f"wire type {wt}")
        out.setdefault(f, []).append(val)
    return out


def utc(stamp):
    return datetime.strptime(stamp, "%Y%m%d_%H%M%S").replace(tzinfo=timezone.utc).timestamp()


def chunk_numbers(folder):
    """Sorted N of the chunk-stream0-N.m4s files present now (the ring buffer leaves gaps)."""
    return sorted(int(m[1]) for f in folder.iterdir() if (m := re.fullmatch(r"chunk-stream0-(\d+)\.m4s", f.name)))


def dash_info(folder):
    """(start offset s from folder time, segment s, total s, first chunk no, chunk count) for a bg_* folder."""
    mpd = (folder / "session.mpd").read_text(encoding="utf-8", errors="replace")
    period = re.search(r'<Period[^>]*start="PT(?:(\d+)H)?(?:(\d+)M)?(?:([\d.]+)S)?"', mpd)
    period_s = sum(float(x or 0) * k for x, k in zip(period.groups(), (3600, 60, 1))) if period else 0.0
    seg = re.search(r'timescale="(\d+)" duration="(\d+)"', mpd)
    seg_s = int(seg[2]) / int(seg[1]) if seg else 3.0
    chunks = chunk_numbers(folder)
    if not chunks:
        return None
    return period_s + (chunks[0] - 1) * seg_s, seg_s, len(chunks) * seg_s, chunks[0], len(chunks)


_names = {}


def app_name(steam_root, appid):
    if appid not in _names:
        name = f"App {appid}"
        lib = steam_root / "steamapps" / "libraryfolders.vdf"
        paths = re.findall(r'"path"\s+"([^"]+)"', lib.read_text(errors="replace")) if lib.is_file() else []
        for p in [str(steam_root)] + paths:
            acf = Path(p.replace("\\\\", "\\")) / "steamapps" / f"appmanifest_{appid}.acf"
            if acf.is_file():
                m = re.search(r'"name"\s+"([^"]+)"', acf.read_text(errors="replace"))
                name = m[1] if m else name
                break
        _names[appid] = name
    return _names[appid]


def scan(cfg):
    c = cfg["sources"]["steam"]
    if not c.get("folder") or not expand(c["folder"]).is_dir():  # not set up yet
        return []
    root = expand(c["folder"])
    steam_root = root.parents[2]  # Steam/userdata/<id>/gamerecordings
    out, titles = [], {}

    def add_bg(folder, rid, kind, title=None):
        m = BG.search(folder.name)
        info = m and dash_info(folder)
        if not info:
            return
        off, seg, total, first, n = info
        appid = m[1]
        out.append(rec(rid, "steam", kind, None, utc(m[2]) + off, total, app_name(steam_root, appid),
                       dash=str(folder), appid=appid, title=title))

    for clip in sorted((root / "clips").glob("clip_*")):
        meta = pb((clip / "clip.pb").read_bytes()) if (clip / "clip.pb").is_file() else {}
        title = (meta.get(7) or [None])[0]
        if title and meta.get(3):
            titles[title.replace(":", "-")] = (meta[3][0], clip)
        for bg in (clip / "video").glob("bg_*"):
            add_bg(bg, f"steam:{clip.name}", "clip", title)
    for bg in sorted((root / "video").glob("bg_*")):
        add_bg(bg, f"steam:{bg.name}", "background")

    # exported MP4s: match the clip title in the filename
    for folder in globbed(c.get("export_folders", [])):
        for f in folder.iterdir():
            hit = f.suffix.lower() in VIDEO_EXTS and titles.get(f.stem)
            if hit:
                appid = re.search(r"clip_(\d+)_", hit[1].name)[1]
                dur = max(0.0, f.stat().st_mtime - hit[0])  # refined by probe in sources.prepare
                out.append(rec(f"steam-export:{f.name}", "steam", "export", f, float(hit[0]), dur,
                               app_name(steam_root, appid), clip=str(hit[1])))
    return out


def prepare(r, work_dir):
    """Stitch a DASH folder to <work_dir>/steam/<id>.mp4 (stream copy, no re-encode). Cached by chunk count."""
    folder = Path(r["extra"]["dash"])
    _, seg, _, first, n = dash_info(folder)
    out = Path(work_dir) / "steam" / f"{folder.parent.parent.name if r['kind'] == 'clip' else folder.name}_{first}_{n}.mp4"
    if out.is_file():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp, part = out.with_suffix(".audio.mp4"), out.with_suffix(".part.mp4")  # part: never cache a half-written file
    numbers = chunk_numbers(folder)
    with open(tmp, "wb") as fa:  # audio is small: write it to a file
        for f in [folder / "init-stream1.m4s"] + [folder / f"chunk-stream1-{k:05d}.m4s" for k in numbers]:
            if f.is_file():
                with open(f, "rb") as src:
                    shutil.copyfileobj(src, fa)
    hevc = 'codecs="hev1' in (folder / "session.mpd").read_text(errors="replace")
    # chunks carry absolute timestamps (ring buffer); make_zero shifts both streams back to 0 together
    args = [tool("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y", "-f", "mp4", "-i", "pipe:0", "-i", str(tmp),
            "-map", "0:v", "-map", "1:a?", "-c", "copy", *(["-tag:v", "hvc1"] if hevc else []),
            "-avoid_negative_ts", "make_zero", "-movflags", "+faststart", str(part)]
    p = subprocess.Popen(args, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        for f in [folder / "init-stream0.m4s"] + [folder / f"chunk-stream0-{k:05d}.m4s" for k in numbers]:
            try:
                with open(f, "rb") as src:
                    shutil.copyfileobj(src, p.stdin)
            except FileNotFoundError:  # ring buffer deleted it after we listed it
                pass
    except OSError:  # ffmpeg exited early: its exit code and stderr say why
        pass
    finally:
        try:
            p.stdin.close()  # without this ffmpeg waits for more input forever
        except OSError:
            pass
    err = p.stderr.read().decode(errors="replace")
    tmp.unlink(missing_ok=True)
    if p.wait() != 0:
        part.unlink(missing_ok=True)
        raise CFError(f"stitching {folder} failed:\n{err[-800:]}")
    part.replace(out)
    return out
