"""Shared helpers for the ClipForge scripts: paths, ffmpeg runner, probing, settings merge."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROFILES_DIR = ROOT / "profiles"
MUSIC_DIR = Path(os.environ.get("CLIPFORGE_MUSIC", ROOT / "music"))
BUNDLED_MUSIC = ROOT / "assets" / "music"
VOICES_DIR = Path(os.environ.get("CLIPFORGE_VOICES", Path.home() / ".clipforge" / "voices"))
PRESETS_FILE = Path(__file__).resolve().parent / "presets.json"
MOODS = ["hype", "chill", "epic", "cinematic", "lofi"]
AUDIO_EXTS = {".mp3", ".wav", ".ogg", ".m4a", ".flac", ".opus", ".aac"}


CONFIG_FILE = Path(os.environ.get("CLIPFORGE_CONFIG", ROOT / "config.json"))
CONFIG_EXAMPLE = ROOT / "config.example.json"


def expand(p):
    """~, %VAR% and $VAR in config paths."""
    return Path(os.path.expandvars(os.path.expanduser(str(p))))


def load_config():
    """Your config.json (git-ignored), or the shipped example until setup_check.py --write-config creates it."""
    path = CONFIG_FILE if CONFIG_FILE.is_file() else CONFIG_EXAMPLE
    return json.loads(path.read_text(encoding="utf-8"))


def output_dir_for(path, cfg=None):
    """<source folder>/output, except files ClipForge made itself (stitched Steam recordings) -> work_output_dir."""
    try:
        cfg = cfg or load_config()
    except CFError:
        cfg = {}
    p = Path(path).resolve()
    if expand(cfg.get("work_dir", "~/.clipforge/work")).resolve() in p.parents:
        return expand(cfg.get("work_output_dir", "~/Videos/ClipForge"))
    return p.parent / cfg.get("output_subdir", "output")


def globbed(patterns):
    """Expand config path patterns (may contain *) to existing directories."""
    out = []
    for pat in patterns:
        p = expand(pat)
        parts = p.parts
        star = next((i for i, s in enumerate(parts) if "*" in s), None)
        hits = [p] if star is None else list(Path(*parts[:star]).glob(str(Path(*parts[star:])))) if Path(*parts[:star]).is_dir() else []
        out += [h for h in hits if h.is_dir()]
    return out


class CFError(Exception):
    """A user-facing error: printed without a traceback."""


def tool(name):
    path = shutil.which(name)
    if not path:
        raise CFError(f"{name} not found on PATH. Run setup_check.py for install steps.")
    return path


def run(args, cwd=None, quiet=True):
    """Run ffmpeg/ffprobe (or anything); raise CFError with the stderr tail on failure."""
    if args[0] in ("ffmpeg", "ffprobe"):
        args = [tool(args[0])] + (["-hide_banner", "-nostdin", "-y"] if args[0] == "ffmpeg" else []) + list(args[1:])
    p = subprocess.run([str(a) for a in args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        tail = "\n".join(p.stderr.strip().splitlines()[-15:])
        raise CFError(f"command failed ({Path(str(args[0])).name}):\n{tail}")
    if not quiet:
        sys.stderr.write(p.stderr)
    return p


def probe(path):
    """Return duration, width, height, fps, has_audio for a media file."""
    if not Path(path).is_file():
        raise CFError(f"file not found: {path}")
    out = run(["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", path]).stdout
    data = json.loads(out)
    v = next((s for s in data["streams"] if s["codec_type"] == "video"), None)
    info = {
        "duration": float(data["format"].get("duration") or 0),
        "has_audio": any(s["codec_type"] == "audio" for s in data["streams"]),
        "has_video": v is not None,
    }
    if v:
        num, den = (v.get("avg_frame_rate") or "0/1").split("/")
        info.update(width=v["width"], height=v["height"], fps=round(float(num) / float(den), 3) if float(den) else 0)
    return info


def deep_merge(base, over):
    out = dict(base)
    for k, v in (over or {}).items():
        out[k] = deep_merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def load_profile(name, brand=None):
    """Profile JSON (+ optional sub-brand overrides). 'default' is used when name is empty."""
    path = Path(name) if name and name.endswith(".json") else PROFILES_DIR / f"{name or 'default'}.json"
    if not path.is_file():
        avail = ", ".join(p.stem for p in PROFILES_DIR.glob("*.json"))
        raise CFError(f"profile not found: {path} (available: {avail})")
    prof = json.loads(path.read_text(encoding="utf-8"))
    brands = prof.pop("brands", {})
    if brand:
        if brand not in brands:
            raise CFError(f"brand '{brand}' not in profile '{prof.get('name')}' (has: {', '.join(brands) or 'none'})")
        prof = deep_merge(prof, brands[brand])
    for key in ("logo",):  # profile-relative asset paths
        if prof.get(key) and not Path(prof[key]).is_absolute():
            prof[key] = str((path.parent / prof[key]).resolve())
    return prof


def profile_for(game, cfg=None):
    """Name of the profile whose game_match is in this game name, else the config default (any game works)."""
    norm = lambda t: (t or "").lower().replace(" ", "")  # noqa: E731
    for p in sorted(PROFILES_DIR.glob("*.json")):
        gm = norm(json.loads(p.read_text(encoding="utf-8")).get("game_match"))
        if gm and gm in norm(game):
            return p.stem
    return (cfg or {}).get("defaults", {}).get("profile", "default")


def load_presets():
    return json.loads(PRESETS_FILE.read_text(encoding="utf-8"))


def ff_path(p):
    """Escape a path for use inside an ffmpeg filter option value (Windows drive colons)."""
    return "'" + str(p).replace("\\", "/").replace(":", "\\:").replace("'", "") + "'"


def main_guard(fn):
    try:
        fn()
    except CFError as e:
        sys.exit(f"error: {e}")
