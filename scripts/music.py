"""Music bed: pick a track by mood, loop/trim to length, fade in/out, duck under narration.

Usage:
  py -3 music.py --mood hype --duration 45 -o bed.wav [--duck narration.wav] [--volume 0.35]
  py -3 music.py --track D:/Music/song.mp3 --duration 45 -o bed.wav
  py -3 music.py --list
  py -3 music.py --cues-all          # rebuild the committed cue sheets of the bundled tracks
"""
import argparse
import hashlib
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cf import AUDIO_EXTS, BUNDLED_MUSIC, CFError, MOODS, MUSIC_DIR, main_guard, probe, run  # noqa: E402

CUES_CACHE = Path.home() / ".clipforge" / "cues"


def tracks(mood, music_dir=MUSIC_DIR):
    """Your tracks in music/<mood>/ if there are any, else the bundled ones."""
    def ls(d):
        return sorted(f for f in (Path(d) / mood).glob("*") if f.suffix.lower() in AUDIO_EXTS)
    return ls(music_dir) or ls(BUNDLED_MUSIC)


def credit(track):
    """The attribution line for a bundled track (goes in the video description), else None."""
    for e in json.loads((BUNDLED_MUSIC / "tracks.json").read_text(encoding="utf-8")):
        if (BUNDLED_MUSIC / e["file"]).resolve() == Path(track).resolve():
            return e["credit"]
    return None


def pick_track(mood, music_dir=MUSIC_DIR, seed=None):
    if mood not in MOODS:
        raise CFError(f"unknown mood '{mood}' (use one of: {', '.join(MOODS)})")
    found = tracks(mood, music_dir)
    return random.Random(seed).choice(found) if found else None


def make_bed(out, duration, mood=None, track=None, duck=None, volume=0.35, fade_in=1.0, fade_out=2.5, seed=None, start=0.0):
    """Write a stereo 48 kHz WAV of exactly `duration` s. Starts `start` s into the track, then loops it from the top.
    Returns the track used, or None when the mood folder is empty."""
    track = Path(track) if track else pick_track(mood, seed=seed)
    if track is None:
        return None
    if not track.is_file():
        raise CFError(f"music track not found: {track}")
    fade_out = min(fade_out, duration / 2)
    chain = (f"[0:a]atrim=start={start:.3f},asetpts=PTS-STARTPTS,aformat=sample_rates=48000:channel_layouts=stereo,"
             f"atrim=0:{duration:.3f},"
             f"afade=t=in:d={min(fade_in, duration / 2):.2f},afade=t=out:st={duration - fade_out:.3f}:d={fade_out:.2f},"
             f"volume={volume}")
    args = ["ffmpeg", "-stream_loop", "-1", "-i", track]
    if duck:
        # Narration drives the compressor: music drops ~10 dB while someone talks, recovers in ~0.5 s.
        args += ["-i", duck]
        graph = (chain + "[m];[1:a]aformat=sample_rates=48000:channel_layouts=stereo,apad[sc];"
                 "[m][sc]sidechaincompress=threshold=0.02:ratio=10:attack=15:release=500:makeup=1[out]")
    else:
        graph = chain + "[out]"
    run(args + ["-filter_complex", graph, "-map", "[out]", "-t", f"{duration:.3f}", "-ar", "48000", "-ac", "2", out])
    return track


def cues(track):
    """Cue sheet of a track, cached: {"bpm", "beats": [s], "strong": [{"t", "strength"}], "drops": [s]}.
    Bundled tracks cache in assets/music/cues/<stem>.json (committed), others in ~/.clipforge/cues/."""
    track = Path(track)
    if BUNDLED_MUSIC.resolve() in track.resolve().parents:
        cache = BUNDLED_MUSIC / "cues" / f"{track.stem}.json"
    else:
        key = hashlib.sha1(f"{track.resolve()}|{track.stat().st_mtime}".encode()).hexdigest()[:16]
        cache = CUES_CACHE / f"{key}.json"
    if cache.is_file():
        return json.loads(cache.read_text(encoding="utf-8"))
    c = analyse(track)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(c), encoding="utf-8")
    return c


def start_for(c, drop_at):
    """Seconds into the track to start so its first drop lands at output time `drop_at`: (start, warning or None)."""
    if not c["drops"]:
        return 0.0, "the track has no detected drop: music starts at 0"
    start = c["drops"][0] - drop_at
    if start < 0:  # never loop backwards: the drop just comes early
        return 0.0, f"drop lands at {c['drops'][0]:.1f}s instead of {drop_at:.1f}s (the track's drop is too early)"
    return round(start, 3), None


def drop_time(c, start):
    """Output time of the first drop the music actually plays when it starts `start` s in, else None."""
    return next((d - start for d in c["drops"] if d >= start), None)


def analyse(track):
    """Beats (spectral-flux onsets, tempo by autocorrelation 60-180 BPM, best-fitting grid), the strongest beats,
    and drops (2 s RMS after t >= 1.8x the 4 s before, snapped to a beat, >= 8 s apart, max 3)."""
    import subprocess
    import numpy as np
    from cf import tool
    sr, hop = 11025, 256
    args = [tool("ffmpeg"), "-v", "error", "-i", str(track), "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"]
    x = np.frombuffer(subprocess.run(args, capture_output=True, check=True).stdout, np.float32)
    if len(x) < sr * 2:
        return {"bpm": 0.0, "beats": [], "strong": [], "drops": []}
    n = (len(x) - 1024) // hop
    frames = np.lib.stride_tricks.as_strided(x, (n, 1024), (x.strides[0] * hop, x.strides[0]))
    power = (frames ** 2).mean(axis=1)
    spec = np.log1p(np.abs(np.fft.rfft(frames * np.hanning(1024), axis=1)))
    flux = np.maximum(0, np.diff(spec, axis=0)).sum(axis=1)
    flux = (flux - flux.mean()) / (flux.std() + 1e-9)
    fps = sr / hop
    ac = np.correlate(flux, flux, "full")[len(flux) - 1:]
    lo, hi = int(fps * 60 / 180), int(fps * 60 / 60)
    rough = lo + int(np.argmax(ac[lo:hi]))
    # refine to a fractional period + phase: integer frames (23 ms) drift by a whole beat over a song
    best = (-1e18, rough, 0.0)
    for period in np.arange(rough - 1, rough + 1, 0.01):
        for phase in np.arange(0, period, 0.5):
            idx = np.round(np.arange(phase, len(flux), period)).astype(int)
            score = flux[idx[idx < len(flux)]].sum()
            if score > best[0]:
                best = (score, period, phase)
    _, period, phase = best
    grid = np.arange(phase, len(flux), period)
    # frame time = window centre; +1 because diff shifts by one frame
    beats = [round(float(((p + 1) * hop + 512) / sr), 3) for p in grid]
    onset = flux[np.round(grid).astype(int).clip(0, len(flux) - 1)]
    lo_on, hi_on = onset.min(), onset.max()
    strong = [{"t": t, "strength": round(float((v - lo_on) / (hi_on - lo_on + 1e-9)), 3)}
              for t, v in zip(beats, onset) if v >= np.percentile(onset, 85)]
    # drops: RMS of the 2 s after t vs the 4 s before (window RMS = sqrt of mean power), via cumulative sums
    cs = np.concatenate([[0], np.cumsum(power)])
    a, b = int(2 * fps), int(4 * fps)
    i = np.arange(b, len(power) - a)
    ratio = np.sqrt(((cs[i + a] - cs[i]) / a) / ((cs[i] - cs[i - b]) / b + 1e-12))
    drops = []
    for j in np.argsort(-ratio):
        if ratio[j] < 1.8 or len(drops) == 3:
            break
        t = (i[j] * hop + 512) / sr
        # the loudness jump is a plateau before the drop: land on the first above-average beat from t on
        t = next((bt for bt, v in zip(beats, onset) if bt >= t - 0.05 and v > 0), round(t, 3))
        if all(abs(t - d) >= 8 for d in drops):
            drops.append(t)
    return {"bpm": round(60 * fps / period, 2), "beats": beats, "strong": strong, "drops": sorted(drops)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mood", choices=MOODS)
    ap.add_argument("--track")
    ap.add_argument("--duration", type=float)
    ap.add_argument("-o", "--out")
    ap.add_argument("--duck", help="narration WAV to duck under")
    ap.add_argument("--volume", type=float, default=0.35)
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--cues-all", action="store_true", help="(re)build assets/music/cues/ for the bundled tracks")
    a = ap.parse_args()
    if a.list:
        for m in MOODS:
            print(f"{m}: {', '.join(t.name for t in tracks(m)) or '(empty)'}")
        return
    if a.cues_all:
        for e in json.loads((BUNDLED_MUSIC / "tracks.json").read_text(encoding="utf-8")):
            track = BUNDLED_MUSIC / e["file"]
            (BUNDLED_MUSIC / "cues" / f"{track.stem}.json").unlink(missing_ok=True)
            c = cues(track)
            print(f"{e['file']}: {c['bpm']} BPM, drops at {c['drops']}")
        return
    if not (a.out and a.duration and (a.mood or a.track)):
        ap.error("need -o, --duration and --mood or --track")
    used = make_bed(a.out, a.duration, a.mood, a.track, a.duck, a.volume)
    if used is None:
        raise CFError(f"no tracks in {MUSIC_DIR / a.mood}; see music/README.md")
    print(f"{a.out}  ({probe(a.out)['duration']:.2f}s from {Path(used).name})")


if __name__ == "__main__":
    main_guard(main)
