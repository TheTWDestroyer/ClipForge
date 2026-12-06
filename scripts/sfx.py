"""Sound effects: pick CC0 files by role and place them on the timeline (transitions, punch-ins, callouts, drops).

Usage:
  py -3 sfx.py --catalog     # rebuild assets/sfx/sfx.json (duration + brightness of every file)
  py -3 sfx.py --list
"""
import argparse
import json
import random
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cf import ROOT, main_guard, probe, tool  # noqa: E402

SFX_DIR = ROOT / "assets" / "sfx"
ROLES = ["impact", "hit", "sting", "whoosh", "rise", "ui"]  # priority order when two land too close
GAP = 0.25  # at most one effect per 0.25 s, or a busy montage turns into noise
BRIGHT_ORDER = {"warm": 0, "balanced": 1, "bright": 2}


def catalog():
    return json.loads((SFX_DIR / "sfx.json").read_text(encoding="utf-8"))


def pick(role, n, seed=None):
    """n files for a role, never the same file twice in a row; warm/balanced files are preferred over bright ones."""
    files = sorted((e for e in catalog() if e["role"] == role), key=lambda e: (BRIGHT_ORDER[e["bright"]], e["file"]))
    soft = [e for e in files if e["bright"] != "bright"]
    pool = [SFX_DIR / e["file"] for e in (soft if len(soft) >= 2 else files)]
    rng, out = random.Random(seed), []
    for _ in range(n):
        out.append(rng.choice([f for f in pool if not out or f != out[-1]] or pool))
    return out


def events(clips, starts, transitions, punches, callouts, overlays, s, drop_at=None):
    """Auto effects as [{"t", "role", "file", "volume"}] sorted by t, thinned to one per GAP s (higher role wins)."""
    raw = [(starts[i] - 0.1, "whoosh") for i, t in enumerate(transitions) if i and t["type"] != "cut"]
    raw += [(t, "impact") for t in punches]
    raw += [(c["start"], {"kill": "hit", "streak": "hit", "death": "sting"}[c["kind"]])
            for c in callouts if c.get("kind") in ("kill", "streak", "death")]
    raw += [(o["start"], "ui") for o in overlays if o.get("style") == "step"]
    rise = None
    if drop_at is not None:
        rise = pick("rise", 1, seed=0)[0]
        dur = next(e["duration"] for e in catalog() if SFX_DIR / e["file"] == rise)
        raw.append((max(0.0, drop_at - dur), "rise"))
    if s.get("sfx_roles"):
        raw = [r for r in raw if r[1] in s["sfx_roles"]]
    kept = []
    for t, role in sorted(raw):
        if kept and t - kept[-1][0] < GAP:
            if ROLES.index(role) < ROLES.index(kept[-1][1]):
                kept[-1] = (t, role)
            continue
        kept.append((t, role))
    files = {role: iter(pick(role, sum(r == role for _, r in kept), seed=0)) for role in set(r for _, r in kept)}
    if rise:
        files["rise"] = iter([rise])
    return [{"t": round(t, 3), "role": role, "file": next(files[role]), "volume": s.get("sfx_volume", 0.6)}
            for t, role in kept]


def brightness(path):
    """Spectral centroid (Hz) of a file, for the warm/balanced/bright label."""
    import numpy as np
    sr = 22050
    x = np.frombuffer(subprocess.run([tool("ffmpeg"), "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(sr),
                                      "-f", "f32le", "-"], capture_output=True, check=True).stdout, np.float32)
    mag = np.abs(np.fft.rfft(x))
    return float((np.fft.rfftfreq(len(x), 1 / sr) * mag).sum() / (mag.sum() + 1e-9))


def build_catalog(log=print):
    """Rewrite sfx.json from the files in assets/sfx/<role>/, keeping each entry's source and license."""
    old = {e["file"]: e for e in (catalog() if (SFX_DIR / "sfx.json").is_file() else [])}
    out = []
    for role in ROLES:
        for f in sorted((SFX_DIR / role).glob("*.ogg")):
            rel = f"{role}/{f.name}"
            c = brightness(f)
            e = dict(old.get(rel, {}), file=rel, role=role, duration=round(probe(f)["duration"], 3),
                     bright="warm" if c < 1500 else "balanced" if c < 3500 else "bright")
            out.append(e)
            log(f"{rel}: {e['duration']}s, centroid {c:.0f} Hz -> {e['bright']}")
    (SFX_DIR / "sfx.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--catalog", action="store_true")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    if a.catalog:
        build_catalog()
    for e in catalog() if a.list else []:
        print(f"{e['file']}: {e['duration']}s {e['bright']}")


if __name__ == "__main__":
    main_guard(main)
