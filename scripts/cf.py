"""Shared helpers for the ClipForge scripts: paths, ffmpeg runner, probing, settings merge."""
import functools
import json
import os
import shutil
import subprocess
import sys
import traceback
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
ERROR_LOG = Path.home() / ".clipforge" / "last_error.log"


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


FILMCRAFT_CLIS = [Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/ArtCraft/FilmCraft/filmcraft-cli.exe",
                  Path(os.environ.get("ProgramFiles", "")) / "ArtCraft/FilmCraft/filmcraft-cli.exe"]


def filmcraft_cli(cfg):
    """config filmcraft.cli, else filmcraft-cli on PATH, else the MSI install folders; None when not installed."""
    own = (cfg.get("filmcraft") or {}).get("cli")
    if own and Path(own).is_file():
        return Path(own)
    found = shutil.which("filmcraft-cli")
    return Path(found) if found else next((p for p in FILMCRAFT_CLIS if p.is_file()), None)


def tool(name):
    path = shutil.which(name)
    if not path:
        raise CFError(f"{name} not found on PATH. Run setup_check.py for install steps.")
    return path


_BAD_FILE = ("That file isn't a video ClipForge can read: it is unfinished or corrupt (e.g. OBS crashed mid-record). "
             "Remux it in OBS with File > Remux Recordings and use the remuxed file.")
# (stderr substring, plain message): first match wins
EXPLAIN = [
    ("No space left", "The disk is full. Free some space (or point work_dir/output at another drive) and try again."),
    ("moov atom not found", _BAD_FILE),
    ("Invalid data found", _BAD_FILE),
    ("Permission denied", "A file is being used by another program or is read-only. Close whatever has it open "
                          "(video player, editor, OBS) and try again."),
    ("No such file or directory", "A file ClipForge needs doesn't exist. Check the paths in your plan or config."),
    ("Unknown encoder", "Your ffmpeg build lacks the libx264 encoder. Install the full ffmpeg build (setup_check.py shows how)."),
    ("Cannot find a valid font", "A font wasn't found. Run setup_check.py to see which profile font is missing."),
    ("out of memory", "ffmpeg ran out of memory. Close other programs, or render a shorter or lower-resolution video."),
]


def explain(stderr):
    """One plain sentence plus a fix for a known ffmpeg/ffprobe failure, else None."""
    return next((msg for key, msg in EXPLAIN if key in stderr), None)


def run(args, cwd=None, quiet=True):
    """Run ffmpeg/ffprobe (or anything); raise CFError with a plain explanation or the stderr tail on failure."""
    if args[0] in ("ffmpeg", "ffprobe"):
        args = [tool(args[0])] + (["-hide_banner", "-nostdin", "-y"] if args[0] == "ffmpeg" else []) + list(args[1:])
    p = subprocess.run([str(a) for a in args], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        msg = explain(p.stderr)
        if msg:
            raise CFError(f"{msg}\n(details: {' | '.join(p.stderr.strip().splitlines()[-3:])})")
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
    fonts = prof.get("fonts", {})
    for role, spec in fonts.items():  # profile-relative font files; a missing one falls back in find_font
        if spec.lower().endswith((".ttf", ".otf")) and not Path(spec).is_absolute():
            fonts[role] = str((path.parent / spec).resolve())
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


PY = "py -3" if sys.platform == "win32" else "python3"
# role -> candidate file names (Windows, macOS, Linux); first one found wins
FONT_FILES = {
    "title": ["impact.ttf", "Impact.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"],
    "body": ["arialbd.ttf", "Arial Bold.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"],
    "symbol": ["seguisym.ttf", "Apple Symbols.ttf", "DejaVuSans.ttf"],  # DejaVuSans has the skull glyph
}
if sys.platform == "win32":
    FONT_DIRS = [Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts",
                 Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft/Windows/Fonts"]
elif sys.platform == "darwin":
    FONT_DIRS = [Path("/System/Library/Fonts"), Path("/System/Library/Fonts/Supplemental"),
                 Path("/Library/Fonts"), Path.home() / "Library/Fonts"]
else:
    FONT_DIRS = [Path("/usr/share/fonts"), Path.home() / ".local/share/fonts", Path.home() / ".fonts"]
FONT_INSTALL = {"win32": "install it via Settings > Personalization > Fonts", "darwin": "install it with Font Book"}


@functools.lru_cache(maxsize=None)
def find_font(spec):
    """A font file path from an existing path, a role (title/body/symbol) or a family name like 'Impact'."""
    if Path(spec).is_file():
        return str(spec)
    role = spec if spec in FONT_FILES else "body"
    base = Path(spec).name  # rglob rejects absolute patterns
    names = ([] if spec in FONT_FILES else [base, f"{base}.ttf", f"{base.lower()}.ttf"]) + FONT_FILES[role]
    for name in names:
        for d in FONT_DIRS:
            hit = (d / name) if (d / name).is_file() else next(d.rglob(name), None) if d.is_dir() else None
            if hit:
                return str(hit)
    how = FONT_INSTALL.get(sys.platform, "sudo apt install fonts-dejavu-core (or your distro's DejaVu fonts package)")
    raise CFError(f"font '{spec}' not found, and no fallback ({', '.join(FONT_FILES[role])}) either: {how}")


def main_guard(fn):
    try:
        fn()
    except CFError as e:
        sys.exit(f"error: {e}")
    except KeyboardInterrupt:
        sys.exit("stopped")
    except Exception as e:
        ERROR_LOG.parent.mkdir(parents=True, exist_ok=True)
        ERROR_LOG.write_text(traceback.format_exc(), encoding="utf-8")
        sys.exit(f"Something unexpected went wrong ({type(e).__name__}: {e}). Full details: {ERROR_LOG}. "
                 "Please include that file if you report a bug.")
