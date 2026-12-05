"""Find footage across all configured sources (OBS, Steam, NVIDIA, any file).

Usage:
  py -3 footage.py list [--game minecraft] [--source obs,steam] [--limit 15]
  py -3 footage.py latest [--game minecraft]          # "my last session"
  py -3 footage.py prepare <id-or-path>                # stitch Steam DASH etc. -> prints JSON with a playable path
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cf import CFError, load_config, main_guard  # noqa: E402
import sources  # noqa: E402


def matches(r, game):
    """Game filter. Recordings with no game (OBS) match any filter: the caller decides from markers/frames."""
    return not game or not r["game"] or game.lower().replace(" ", "") in r["game"].lower().replace(" ", "")


def find(key, cfg, recs=None):
    recs = recs if recs is not None else sources.scan_all(cfg)
    hit = next((r for r in recs if r["id"] == key), None)
    return hit or sources.identify(key, cfg, recs)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["list", "latest", "prepare"])
    ap.add_argument("target", nargs="?")
    ap.add_argument("--game")
    ap.add_argument("--source")
    ap.add_argument("--limit", type=int, default=15)
    a = ap.parse_args()
    cfg = load_config()
    only = a.source.split(",") if a.source else None
    if a.cmd == "prepare":
        if not a.target:
            raise CFError("prepare needs a recording id or a file path")
        print(json.dumps(sources.prepare(find(a.target, cfg), cfg), indent=1))
        return
    recs = [r for r in sources.scan_all(cfg, only) if matches(r, a.game)]
    if a.cmd == "latest":
        if not recs:
            raise CFError("no footage found; check folders in config.json (setup_check.py)")
        tagged = [r for r in recs if r["game"]] if a.game else recs
        best = tagged[0] if tagged else recs[0]
        # newer untagged recordings (OBS has no game name) may be the real session: let the caller check them
        alts = [r for r in recs if not r["game"] and r["start"] > best["start"]][:3] if a.game else recs[1:4]
        print(json.dumps({"recording": best, "alternatives": alts}, indent=1))
        return
    for r in recs[: a.limit]:
        ev = f" [{r['extra']['event']}]" if r["extra"].get("event") else ""
        print(f"{sources.iso(r['start'])}  {r['duration'] / 60:6.1f}m  {r['source']:<7} {r['kind']:<10} "
              f"{r['game'] or '-':<18} {r['id']}{ev}")


if __name__ == "__main__":
    main_guard(main)
