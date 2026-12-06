"""Check ClipForge's dependencies and folders; print exact install commands for anything missing.

Usage: py -3 setup_check.py [--json] [--write-config]
  --write-config  detect OBS / Steam / NVIDIA / Minecraft paths and your Minecraft name into config.json
                  (keeps everything else in the file)
Exit code 0 when the required parts (ffmpeg, ffprobe, filters, config) are present; optional parts only warn.
"""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cf import (AUDIO_EXTS, BUNDLED_MUSIC, CONFIG_FILE, MOODS, MUSIC_DIR, PROFILES_DIR, VOICES_DIR, expand, globbed,  # noqa: E402
                load_config, load_profile)

PY = "py -3" if os.name == "nt" else "python3"
FILTERS = ["drawtext", "xfade", "acrossfade", "scdet", "sidechaincompress", "silencedetect", "astats", "zoompan"]
FILMCRAFT_CLIS = [Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/ArtCraft/FilmCraft/filmcraft-cli.exe",
                  Path(os.environ.get("ProgramFiles", "")) / "ArtCraft/FilmCraft/filmcraft-cli.exe"]
HOME, APPDATA = Path.home(), Path(os.environ.get("APPDATA", ""))


def has_module(name):
    return importlib.util.find_spec(name) is not None


def detect():
    """Best-guess config values from this machine."""
    obs = set()
    for ini in (APPDATA / "obs-studio/basic/profiles").glob("*/basic.ini"):
        text = ini.read_text(errors="replace")
        obs |= {m.strip().replace("\\", "/") for m in re.findall(r"^(?:RecFilePath|FilePath)=(.+)$", text, re.M)}
    steam = sorted(Path("C:/Program Files (x86)/Steam/userdata").glob("*/gamerecordings"))
    logs = [p for p in ["%APPDATA%/.minecraft/logs", "~/curseforge/minecraft/Instances/*/logs",
                        "%APPDATA%/PrismLauncher/instances/*/.minecraft/logs", "%APPDATA%/ModrinthApp/profiles/*/logs"]
            if globbed([p])]
    latest = APPDATA / ".minecraft/logs/latest.log"
    m = re.search(r"Setting user: (\w+)", latest.read_text(errors="replace")) if latest.is_file() else None
    return {"obs": sorted(p for p in obs if Path(p).is_dir()),
            "steam": steam[0].as_posix() if steam else "",
            "nvidia": ["~/Videos"] if (HOME / "Videos").is_dir() else [],
            "mc_logs": logs, "player": m[1] if m else ""}


def write_config():
    cfg = load_config()
    d = detect()
    src = cfg.setdefault("sources", {})
    if d["obs"]:
        src.setdefault("obs", {"enabled": True})["folders"] = d["obs"]
    if d["steam"]:
        src.setdefault("steam", {"enabled": True, "export_folders": ["~/Videos"]})["folder"] = d["steam"]
    if d["nvidia"]:
        src.setdefault("nvidia", {"enabled": True})["folders"] = d["nvidia"]
    if d["mc_logs"]:
        cfg.setdefault("markers", {}).setdefault("minecraft_log", {})["log_dirs"] = d["mc_logs"]
    if d["player"]:
        cfg["player_name"] = d["player"]
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    print(f"updated {CONFIG_FILE} with:\n{json.dumps(d, indent=1)}\n")


def main():
    if "--write-config" in sys.argv:
        write_config()
    results = []  # (name, ok, required, detail, fix)

    def add(name, ok, required, detail="", fix=""):
        results.append({"name": name, "ok": bool(ok), "required": required, "detail": detail, "fix": "" if ok else fix})

    add("python >= 3.9", sys.version_info >= (3, 9), True, sys.version.split()[0], "winget install -e --id Python.Python.3.12")

    ff_fix = ("winget install -e --id Gyan.FFmpeg   (then open a NEW terminal / restart Claude Code so PATH updates)"
              if os.name == "nt" else "install ffmpeg with your package manager")
    for exe in ("ffmpeg", "ffprobe"):
        add(exe, shutil.which(exe), True, shutil.which(exe) or "not on PATH", ff_fix)
    if shutil.which("ffmpeg"):
        out = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True).stdout
        missing = [f for f in FILTERS if f" {f} " not in out]
        add("ffmpeg filters", not missing, True, "missing: " + ", ".join(missing) if missing else "all present",
            "install a full ffmpeg build: winget install -e --id Gyan.FFmpeg")

    # Narration
    add("piper-tts (offline narration)", has_module("piper_tts") or has_module("piper"), False, "",
        f"{PY} -m pip install --user piper-tts")
    voice = load_profile("default").get("voice", {}).get("piper_voice", "en_US-ryan-high")
    add(f"piper voice '{voice}'", (VOICES_DIR / f"{voice}.onnx").is_file(), False, str(VOICES_DIR),
        f'{PY} -m piper_tts.download_voices --download-dir "{VOICES_DIR}" {voice}')
    add("edge-tts (online narration)", has_module("edge_tts"), False, "", f"{PY} -m pip install --user edge-tts")

    # Analysis extras
    add("faster-whisper (mic transcripts / auto-captions)", has_module("faster_whisper"), False, "",
        f"{PY} -m pip install --user faster-whisper")
    add("numpy (beat sync, vision cues)", has_module("numpy"), False, "", f"{PY} -m pip install --user numpy")
    add("OpenCV (vision_detect template cues)", has_module("cv2"), False, "",
        f"{PY} -m pip install --user opencv-python-headless")

    # Music
    n = lambda d: sum(1 for f in d.glob("*") if f.suffix.lower() in AUDIO_EXTS)
    counts = {m: f"{n(MUSIC_DIR / m) or n(BUNDLED_MUSIC / m)}{'' if n(MUSIC_DIR / m) else ' (bundled)'}" for m in MOODS}
    add("music library", any(int(v.split()[0]) for v in counts.values()), False,
        ", ".join(f"{m}:{v}" for m, v in counts.items()),
        f"drop royalty-free tracks into {MUSIC_DIR}\\<mood>\\ (see music/README.md)")

    # Config + folders
    try:
        cfg = load_config()
        src = cfg.get("sources", {})
        folders = [("OBS", f) for f in src.get("obs", {}).get("folders", [])] + \
                  [("Steam recordings", src.get("steam", {}).get("folder", ""))] + \
                  [("NVIDIA", f) for f in src.get("nvidia", {}).get("folders", [])]
        for name, f in folders:
            add(f"{name} folder", f and expand(f).is_dir(), False, f or "(not set)",
                f"fix the path in {CONFIG_FILE} or run: {PY} setup_check.py --write-config")
        mc = globbed(cfg.get("markers", {}).get("minecraft_log", {}).get("log_dirs", []))
        add("Minecraft log folders", mc, False, f"{len(mc)} found", f"set markers.minecraft_log.log_dirs in {CONFIG_FILE}")
        add("Minecraft player name", cfg.get("player_name"), False, cfg.get("player_name", ""),
            f"set player_name in {CONFIG_FILE} (each log's 'Setting user:' line is used first anyway)")
    except (OSError, json.JSONDecodeError) as e:
        add("config.json", False, True, str(e), f"{PY} setup_check.py --write-config")

    # Profiles: fonts and logos referenced must exist (brands included)
    for p in sorted(PROFILES_DIR.glob("*.json")):
        raw = json.loads(p.read_text(encoding="utf-8"))
        for brand in [None] + list(raw.get("brands", {})):
            prof = load_profile(str(p), brand)
            bad = [f for f in prof.get("fonts", {}).values() if f and not Path(f).is_file()]
            if prof.get("logo") and not Path(prof["logo"]).is_file():
                bad.append(prof["logo"])
            add(f"profile {p.stem}{'/' + brand if brand else ''}: fonts/logo", not bad, False,
                "missing: " + ", ".join(bad) if bad else "ok", f"fix the paths in {p} (missing files are skipped at render)")

    # FilmCraft (optional touch-up step)
    fc = shutil.which("filmcraft-cli") or next((p for p in FILMCRAFT_CLIS if p.is_file()), None)
    add("FilmCraft (optional touch-ups)", fc, False, str(fc or "not installed"),
        "install the MSI from https://github.com/storytold/filmcraft/releases (see README 'FilmCraft')")
    add("FILMCRAFT_CONTROL_TOKEN", os.environ.get("FILMCRAFT_CONTROL_TOKEN"), False, "",
        "powershell -File scripts\\start_filmcraft.ps1   (creates the token and starts FilmCraft; restart Claude Code once)")

    if "--json" in sys.argv:
        print(json.dumps(results, indent=2))
    else:
        for r in results:
            mark = "OK  " if r["ok"] else ("FAIL" if r["required"] else "warn")
            print(f"[{mark}] {r['name']}" + (f"  ({r['detail']})" if r["detail"] else ""))
            if r["fix"]:
                print(f"        fix: {r['fix']}")
    sys.exit(0 if all(r["ok"] for r in results if r["required"]) else 1)


if __name__ == "__main__":
    main()
