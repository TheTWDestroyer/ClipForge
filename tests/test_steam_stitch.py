"""Steam DASH stitch survives a chunk vanishing mid-read. Needs ffmpeg. Run: py -3 tests/test_steam_stitch.py"""
import shutil
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from cf import run  # noqa: E402
from sources import steam  # noqa: E402

tmp = Path(tempfile.mkdtemp())  # not TemporaryDirectory: a hung ffmpeg would hide the assert behind a cleanup error
folder = tmp / "bg_123_20261201_210000"
folder.mkdir()
run(["ffmpeg", "-f", "lavfi", "-i", "testsrc2=s=320x240:r=30:d=12", "-f", "lavfi", "-i", "sine=d=12",
     "-c:v", "libx264", "-g", "30", "-c:a", "aac", "-f", "dash", "-seg_duration", "3",
     "-use_template", "1", "-use_timeline", "0", "session.mpd"], cwd=folder)  # dash muxer ignores backslash dirs
(folder / "chunk-stream0-00002.m4s").unlink()  # ring buffer deleted it mid-read


def video_s(f):  # the video stream alone: the audio file always covers every chunk
    return float(run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=duration",
                      "-of", "csv=p=0", f]).stdout)


rec = {"kind": "background", "extra": {"dash": str(folder)}}
box = []
th = threading.Thread(target=lambda: box.append(steam.prepare(rec, tmp / "work")), daemon=True)
th.start()
th.join(60)
assert not th.is_alive(), "stitch hung"
out = box[0]
assert out.is_file() and video_s(out) > 7, video_s(out)  # chunks 1, 3, 4 = 9 s (chunk 4 must not be dropped)
assert not list((tmp / "work" / "steam").glob("*.part.mp4"))

# Windows refuses to open a chunk pending deletion (PermissionError): skip it, don't stop and cache a short clip
def refusing_open(f, *a, **k):
    if Path(f).name in ("chunk-stream0-00003.m4s", "chunk-stream1-00003.m4s"):
        raise PermissionError(13, "pending delete", str(f))
    return open(f, *a, **k)


steam.open = refusing_open  # module global shadows the builtin inside steam.py
try:
    out = steam.prepare(rec, tmp / "work2")
finally:
    del steam.open
assert video_s(out) > 5, video_s(out)  # chunks 1 and 4 (6 s), not chunk 1 alone (3 s)
shutil.rmtree(tmp, ignore_errors=True)
print("steam stitch: all checks passed")
