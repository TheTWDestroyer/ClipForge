"""Narration: text -> WAV with Piper (offline, default) or edge-tts (online).

Usage:
  py -3 tts.py "Welcome back to the server" -o line.wav [--engine piper|edge] [--voice NAME] [--speed 1.1]
  py -3 tts.py "..." -o line.wav --profile minecraft     # engine/voice/speed from the profile
"""
import argparse
import importlib.util
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cf import CFError, VOICES_DIR, load_profile, main_guard, probe, run  # noqa: E402

PY = sys.executable


def piper_module():
    """Newer piper-tts installs the piper_tts module, older ones piper."""
    return "piper_tts" if importlib.util.find_spec("piper_tts") else "piper"


def synthesize(text, out_wav, engine="piper", voice=None, speed=1.0):
    """Write 48 kHz stereo WAV of `text` to out_wav; returns its duration in seconds."""
    text = text.strip()
    if not text:
        raise CFError("narration text is empty")
    if not 0.5 <= speed <= 2.0:
        raise CFError(f"narration speed {speed} out of range 0.5-2.0")
    out_wav = Path(out_wav)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / "raw"
        if engine == "piper":
            voice = voice or "en_US-ryan-high"
            model = Path(voice) if voice.endswith(".onnx") else VOICES_DIR / f"{voice}.onnx"
            if not model.is_file():
                raise CFError(f"Piper voice model missing: {model}\n  fix: {Path(PY).name} -m {piper_module()}.download_voices "
                              f'--download-dir "{VOICES_DIR}" {voice}')
            raw = raw.with_suffix(".wav")
            p = subprocess.run([PY, "-m", piper_module(), "-m", str(model), "-f", str(raw), "--length-scale", f"{1 / speed:.3f}"],
                               input=text, capture_output=True, text=True, encoding="utf-8")
            if p.returncode != 0:
                raise CFError(f"piper failed (pip install --user piper-tts?):\n{p.stderr[-800:]}")
        elif engine == "edge":
            raw = raw.with_suffix(".mp3")
            rate = f"{round((speed - 1) * 100):+d}%"
            p = subprocess.run([PY, "-m", "edge_tts", "--voice", voice or "en-US-GuyNeural", f"--rate={rate}",
                                "--text", text, "--write-media", str(raw)], capture_output=True, text=True, encoding="utf-8")
            if p.returncode != 0:
                raise CFError(f"edge-tts failed (needs internet; pip install --user edge-tts):\n{p.stderr[-800:]}")
        else:
            raise CFError(f"unknown TTS engine '{engine}' (use piper or edge)")
        run(["ffmpeg", "-i", raw, "-ar", "48000", "-ac", "2", out_wav])
    return probe(out_wav)["duration"]


def voice_settings(profile_voice, engine=None):
    """(engine, voice, speed) from a profile's 'voice' block, with an optional engine override."""
    engine = engine or profile_voice.get("engine", "piper")
    voice = profile_voice.get("piper_voice" if engine == "piper" else "edge_voice")
    return engine, voice, float(profile_voice.get("speed", 1.0))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("text")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--engine", choices=["piper", "edge"])
    ap.add_argument("--voice")
    ap.add_argument("--speed", type=float)
    ap.add_argument("--profile", default="default")
    ap.add_argument("--brand")
    a = ap.parse_args()
    engine, voice, speed = voice_settings(load_profile(a.profile, a.brand).get("voice", {}), a.engine)
    dur = synthesize(a.text, a.out, engine, a.voice or voice, a.speed or speed)
    print(f"{a.out}  ({dur:.2f}s, {engine})")


if __name__ == "__main__":
    main_guard(main)
