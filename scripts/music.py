"""Music bed: pick a track by mood, loop/trim to length, fade in/out, duck under narration.

Usage:
  py -3 music.py --mood hype --duration 45 -o bed.wav [--duck narration.wav] [--volume 0.35]
  py -3 music.py --track D:/Music/song.mp3 --duration 45 -o bed.wav
  py -3 music.py --list
"""
import argparse
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cf import AUDIO_EXTS, CFError, MOODS, MUSIC_DIR, main_guard, probe, run  # noqa: E402


def tracks(mood, music_dir=MUSIC_DIR):
    return sorted(f for f in (Path(music_dir) / mood).glob("*") if f.suffix.lower() in AUDIO_EXTS)


def pick_track(mood, music_dir=MUSIC_DIR, seed=None):
    if mood not in MOODS:
        raise CFError(f"unknown mood '{mood}' (use one of: {', '.join(MOODS)})")
    found = tracks(mood, music_dir)
    return random.Random(seed).choice(found) if found else None


def make_bed(out, duration, mood=None, track=None, duck=None, volume=0.35, fade_in=1.0, fade_out=2.5, seed=None):
    """Write a stereo 48 kHz WAV of exactly `duration` s. Returns the track used, or None when the mood folder is empty."""
    track = Path(track) if track else pick_track(mood, seed=seed)
    if track is None:
        return None
    if not track.is_file():
        raise CFError(f"music track not found: {track}")
    fade_out = min(fade_out, duration / 2)
    chain = (f"[0:a]aformat=sample_rates=48000:channel_layouts=stereo,atrim=0:{duration:.3f},"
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


def beats(track, limit=None):
    """Beat times (s) of a track: spectral-flux onsets, tempo by autocorrelation (60-180 BPM), best-fitting grid."""
    import subprocess
    import numpy as np
    from cf import tool
    sr, hop = 11025, 256
    args = [tool("ffmpeg"), "-v", "error", "-i", str(track)] + (["-t", str(limit)] if limit else []) + \
        ["-ac", "1", "-ar", str(sr), "-f", "f32le", "-"]
    x = np.frombuffer(subprocess.run(args, capture_output=True, check=True).stdout, np.float32)
    if len(x) < sr * 2:
        return []
    n = (len(x) - 1024) // hop
    frames = np.lib.stride_tricks.as_strided(x, (n, 1024), (x.strides[0] * hop, x.strides[0]))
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
    # frame time = window centre; +1 because diff shifts by one frame
    return [round(float(((p + 1) * hop + 512) / sr), 3) for p in np.arange(phase, len(flux), period)]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mood", choices=MOODS)
    ap.add_argument("--track")
    ap.add_argument("--duration", type=float)
    ap.add_argument("-o", "--out")
    ap.add_argument("--duck", help="narration WAV to duck under")
    ap.add_argument("--volume", type=float, default=0.35)
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    if a.list:
        for m in MOODS:
            print(f"{m}: {', '.join(t.name for t in tracks(m)) or '(empty)'}")
        return
    if not (a.out and a.duration and (a.mood or a.track)):
        ap.error("need -o, --duration and --mood or --track")
    used = make_bed(a.out, a.duration, a.mood, a.track, a.duck, a.volume)
    if used is None:
        raise CFError(f"no tracks in {MUSIC_DIR / a.mood}; see music/README.md")
    print(f"{a.out}  ({probe(a.out)['duration']:.2f}s from {Path(used).name})")


if __name__ == "__main__":
    main_guard(main)
