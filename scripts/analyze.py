"""Analyze footage -> analysis.json (+ frame samples and contact sheets for Claude to look at).

Usage:
  py -3 analyze.py <file-or-recording-id> [--profile minecraft] [--brand X] [--every 3] [--max-frames 300]
                   [--transcribe] [--model base] [--scenes|--no-scenes] [--no-frames] [--slim]
Output: <output dir>/<name>.analysis/analysis.json, frames/f_00001.jpg..., sheets/sheet_001.jpg...
"""
import argparse
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cf import CFError, ff_path, find_font, load_config, load_profile, main_guard, profile_for, output_dir_for, probe, run  # noqa: E402
import footage  # noqa: E402
import markers  # noqa: E402
import sources  # noqa: E402

LETTER = {"kill": "K", "death": "D", "achievement": "A", "manual": "M", "highlight": "H", "chat": "C", "custom": "X"}


def audio_levels(path, window=0.5):
    """(levels [(t, rms_db)], silences [(start, end)]) in one decode pass."""
    n = int(8000 * window)
    p = run(["ffmpeg", "-i", path, "-vn", "-ac", "1", "-ar", "8000", "-af",
             f"asetnsamples={n}:p=0,astats=metadata=1:reset=1,"
             "ametadata=print:key=lavfi.astats.Overall.RMS_level:file=-,silencedetect=n=-40dB:d=1.5",
             "-f", "null", "-"])
    times = [float(x) for x in re.findall(r"pts_time:([\d.]+)", p.stdout)]
    vals = [float(x) if x not in ("-inf", "inf", "nan") else -90.0
            for x in re.findall(r"RMS_level=(\S+)", p.stdout)]
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", p.stderr)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", p.stderr)]
    return list(zip(times, vals)), [(round(a, 2), round(b, 2)) for a, b in zip(starts, ends + [None] * len(starts)) if b]


def action_moments(levels, top=15):
    """Loud stretches well above the recording's typical level."""
    if not levels:
        return []
    vals = sorted(v for _, v in levels)
    median, p90 = vals[len(vals) // 2], vals[int(len(vals) * 0.9)]
    thr = max(median + 8, p90)
    runs, cur = [], None
    for t, v in levels:
        if v >= thr and v > -60:
            if cur and t - cur["end"] <= 1.0:
                cur["end"], cur["peak_db"] = t + 0.5, max(cur["peak_db"], v)
                cur["peak_t"] = t if v >= cur["peak_db"] else cur["peak_t"]
            else:
                cur = {"start": t, "end": t + 0.5, "peak_db": v, "peak_t": t}
                runs.append(cur)
    best = sorted(runs, key=lambda r: r["peak_db"], reverse=True)[:top]
    return sorted(({k: round(v, 2) for k, v in r.items()} | {"above_median_db": round(r["peak_db"] - median, 1)}
                   for r in best), key=lambda r: r["start"])


def scenes(path, threshold=12):
    p = run(["ffmpeg", "-hwaccel", "auto", "-i", path, "-an", "-vf", f"fps=4,scale=256:-2,scdet=threshold={threshold}",
             "-f", "null", "-"])
    return [round(float(x), 2) for x in re.findall(r"lavfi\.scd\.time: ([\d.]+)", p.stderr)]


def sample_times(duration, every, max_frames, marks):
    every = max(every, duration / max_frames) if max_frames else every
    times = {round(t * every, 1) for t in range(int(duration / every) + 1)}
    near = {}
    for m in marks:  # denser around markers: every second from -3 s to +3 s
        for d in range(-3, 4):
            t = round(m["time_s"] + d, 1)
            if 0 <= t < duration:
                times.add(t)
                near.setdefault(t, f"{m['type']}@{m['time_s']}")
    return sorted(t for t in times if t < duration - 0.1), near, every


def extract_frames(path, times, near, outdir, font="body"):
    fdir, sdir = outdir / "frames", outdir / "sheets"
    for d in (fdir, sdir):
        d.mkdir(parents=True, exist_ok=True)
        for old in d.glob("*.jpg"):
            old.unlink()

    def one(args):
        i, t = args
        label = f"{int(t // 60)}m{t % 60:04.1f}s" + (f" {LETTER[near[t].split('@')[0]]}" if t in near else "")
        run(["ffmpeg", "-ss", f"{t:.2f}", "-i", path, "-frames:v", "1", "-vf",
             f"scale=320:-2,drawtext=fontfile={ff_path(find_font(font))}:text='{label}':fontsize=18:fontcolor=white:"
             "box=1:boxcolor=black@0.6:boxborderw=4:x=6:y=6", "-q:v", "5", fdir / f"f_{i:05d}.jpg"])

    with ThreadPoolExecutor(4) as ex:
        list(ex.map(one, enumerate(times, 1)))
    run(["ffmpeg", "-framerate", "1", "-i", fdir / "f_%05d.jpg", "-vf", "tile=5x5:padding=4:margin=4",
         "-q:v", "4", sdir / "sheet_%03d.jpg"])
    frames = [{"i": i, "t": t, "file": f"frames/f_{i:05d}.jpg", "sheet": f"sheets/sheet_{(i - 1) // 25 + 1:03d}.jpg",
               **({"near": near[t]} if t in near else {})} for i, t in enumerate(times, 1)]
    return frames, sorted(f"sheets/{p.name}" for p in sdir.glob("*.jpg"))


def transcribe(path, model="base", device="cpu"):
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        raise CFError("faster-whisper not installed: py -3 -m pip install --user faster-whisper")
    wm = WhisperModel(model, device=device, compute_type="int8" if device == "cpu" else "float16")
    segs, _ = wm.transcribe(str(path), word_timestamps=True, vad_filter=True)
    return [{"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip(),
             "words": [{"start": round(w.start, 2), "end": round(w.end, 2), "word": w.word} for w in (s.words or [])]}
            for s in segs]


def candidates(marks, moments, duration, rolls):
    """Clip windows around markers (pre/post-roll per type), merged when they overlap; then loud moments."""
    wins = []
    for m in marks:
        if "end_s" in m:
            a, b = m["time_s"], m["end_s"]
            a = max(a, b - 15)  # a long saved clip: its last 15 s holds the moment
        else:
            pre, post = rolls.get(m["type"], [3, 3])
            a, b = m["time_s"] - pre, m["time_s"] + post
        wins.append({"in": max(0.0, a), "out": min(duration, b), "markers": [m], "audio": False})
    for mo in moments:
        if not any(w["in"] <= mo["peak_t"] <= w["out"] for w in wins):
            wins.append({"in": max(0.0, mo["peak_t"] - 3), "out": min(duration, mo["peak_t"] + 2), "markers": [],
                         "audio": True})
        else:
            for w in wins:
                w["audio"] |= w["in"] <= mo["peak_t"] <= w["out"]
    wins.sort(key=lambda w: w["in"])
    merged = []
    for w in wins:
        if merged and w["in"] <= merged[-1]["out"]:
            merged[-1]["out"] = max(merged[-1]["out"], w["out"])
            merged[-1]["markers"] += w["markers"]
            merged[-1]["audio"] |= w["audio"]
        else:
            merged.append(dict(w))
    out = []
    for w in merged:
        ms = w["markers"]
        out.append({"in": round(w["in"], 2), "out": round(w["out"], 2),
                    "types": sorted({m["type"] for m in ms}) or ["audio_peak"],
                    "labels": [m["label"] for m in ms][:5],
                    "must_include": any(m["type"] == "manual" for m in ms),
                    "score": round(sum(m["priority"] * m["confidence"] for m in ms) + (1 if w["audio"] else 0), 2)})
    return out


def brief(result, outdir, top=25):
    """Compact summary for /clipforgeslim: top candidates, loud moments, and only the sheets that show them."""
    cands = sorted(sorted(result["candidates"], key=lambda c: -c["score"])[:top], key=lambda c: c["in"])
    sheets = sorted({f["sheet"] for f in result["frames"] if any(c["in"] <= f["t"] <= c["out"] for c in cands)})
    return {"candidates": [[c["in"], c["out"], "+".join(c["types"]), "; ".join(c["labels"][:2]), c["score"]]
                           + (["MUST"] if c["must_include"] else []) for c in cands],
            "loud": [[round(m["start"], 1), round(m["end"], 1)] for m in result["action_moments"][:10]],
            "sheets": [str(outdir / s) for s in sheets],
            "other_sheets": len(result["contact_sheets"]) - len(sheets)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("target", help="video file path or a recording id from footage.py")
    ap.add_argument("--profile", help="default: the profile matching the recording's game, else config defaults.profile")
    ap.add_argument("--brand")
    ap.add_argument("--every", type=float, default=3.0, help="seconds between frame samples")
    ap.add_argument("--max-frames", type=int, help="default 300, or 100 with --slim")
    ap.add_argument("--transcribe", action="store_true")
    ap.add_argument("--model", default="base")
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--scenes", dest="scenes", action="store_true", default=None)
    ap.add_argument("--no-scenes", dest="scenes", action="store_false")
    ap.add_argument("--no-frames", action="store_true")
    ap.add_argument("--slim", action="store_true", help="fewer frames; print a compact brief instead of the summary")
    a = ap.parse_args()
    if a.max_frames is None:
        a.max_frames = 100 if a.slim else 300

    cfg = load_config()
    recs = sources.scan_all(cfg)
    rec = sources.prepare(footage.find(a.target, cfg, recs), cfg)
    prof = load_profile(a.profile or profile_for(rec.get("game"), cfg), a.brand)
    path = rec["path"]
    info = probe(path)
    outdir = output_dir_for(path, cfg) / f"{Path(path).stem}.analysis"
    outdir.mkdir(parents=True, exist_ok=True)
    log = lambda msg: print(msg, file=sys.stderr)  # noqa: E731
    log(f"analyzing {path} ({info['duration'] / 60:.1f} min, started {sources.iso(rec['start'])}, game {rec.get('game') or '?'}, profile {prof.get('name')})")

    marks = markers.collect_all(rec, cfg, prof, recs, log)
    levels, silences = audio_levels(path) if info["has_audio"] else ([], [])
    moments = action_moments(levels)
    do_scenes = a.scenes if a.scenes is not None else info["duration"] <= 1800  # long files: opt in, it decodes everything
    scene_cuts = scenes(path) if do_scenes else None
    frames, sheets = [], []
    if not a.no_frames:
        times, near, every = sample_times(info["duration"], a.every, a.max_frames, marks)
        log(f"sampling {len(times)} frames (every {every:.1f}s + around markers)")
        frames, sheets = extract_frames(path, times, near, outdir, prof.get("fonts", {}).get("body") or "body")
    transcript = transcribe(path, a.model, a.device) if a.transcribe else None

    result = {
        "source": str(Path(path).resolve()), "recording": {k: rec[k] for k in ("id", "source", "kind", "game", "start")},
        "start_local": sources.iso(rec["start"]), "output_dir": str(output_dir_for(path, cfg)),
        **{k: info.get(k) for k in ("duration", "width", "height", "fps", "has_audio")},
        "profile": prof.get("name"), "markers": marks,
        "marker_counts": {t: sum(1 for m in marks if m["type"] == t) for t in markers.TYPES if any(m["type"] == t for m in marks)},
        "candidates": candidates(marks, moments, info["duration"], markers.rolls(prof)),
        "action_moments": moments, "silences": silences, "scene_cuts": scene_cuts,
        "frames_dir": str(outdir), "contact_sheets": sheets, "frames": frames, "transcript": transcript,
    }
    out = outdir / "analysis.json"
    out.write_text(json.dumps(result, indent=1), encoding="utf-8")
    if a.slim:
        print(json.dumps({"analysis": str(out), "duration": info["duration"], "markers": result["marker_counts"],
                          **brief(result, outdir)}, separators=(",", ":")))
        return
    print(json.dumps({"analysis": str(out), "duration": info["duration"], "markers": result["marker_counts"],
                      "candidates": len(result["candidates"]), "contact_sheets": [str(outdir / s) for s in sheets],
                      "transcript_segments": len(transcript) if transcript is not None else None}, indent=1))


if __name__ == "__main__":
    main_guard(main)
