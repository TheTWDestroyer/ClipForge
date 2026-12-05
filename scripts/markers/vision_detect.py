"""Fallback visual cue detection for any game (lower confidence than logs/timelines).

Profile marker_rules.vision_cues, each:
  {"kind": "tint",     "type": "death", "label": "death screen", "color": [140, 20, 20], "tolerance": 70,
   "min_fraction": 0.55, "region": [x, y, w, h]}            # share of pixels near a color (red death tint)
  {"kind": "template", "type": "death", "template": "assets/you_died.png", "ref_width": 1920,
   "threshold": 0.75, "region": [...]}                      # OpenCV template match (template cut from a 1920-wide frame)
  {"kind": "change",   "type": "kill", "region": [0.75, 0.0, 0.25, 0.25], "threshold": 25}
                                                            # mean pixel change in a region (kill feed)
Optional per cue: cooldown (s, default 6), confidence (max, default 0.5). Region fractions default to the full frame.
Frames are sampled every markers.vision_detect.sample_every seconds (default 0.5) at 320 px wide.
"""
import subprocess
from pathlib import Path

import numpy as np

from cf import PROFILES_DIR, probe, tool
from . import mk

W = 320


def frames(path, every):
    info = probe(path)
    h = max(2, round(W * info["height"] / info["width"] / 2) * 2)
    p = subprocess.Popen([tool("ffmpeg"), "-v", "error", "-hwaccel", "auto", "-i", str(path), "-vf",
                          f"fps=1/{every},scale={W}:{h}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         stdout=subprocess.PIPE)
    size, i = W * h * 3, 0
    while True:
        buf = p.stdout.read(size)
        if len(buf) < size:
            break
        yield i * every, np.frombuffer(buf, np.uint8).reshape(h, W, 3)
        i += 1
    p.wait()


def crop(img, region):
    x, y, w, h = region or (0, 0, 1, 1)
    H, Wd = img.shape[:2]
    return img[int(y * H):max(int(y * H) + 1, int((y + h) * H)), int(x * Wd):max(int(x * Wd) + 1, int((x + w) * Wd))]


def score(cue, img, prev, cache):
    """0-1 strength of the cue in this frame."""
    roi = crop(img, cue.get("region"))
    kind = cue.get("kind")
    if kind == "tint":
        dist = np.linalg.norm(roi.astype(np.int16) - np.array(cue["color"], np.int16), axis=2)
        frac = float((dist < cue.get("tolerance", 70)).mean())
        return frac if frac >= cue.get("min_fraction", 0.5) else 0.0
    if kind == "change":
        if prev is None:
            return 0.0
        diff = float(np.abs(roi.astype(np.int16) - crop(prev, cue.get("region")).astype(np.int16)).mean())
        return min(1.0, diff / 100) if diff >= cue.get("threshold", 25) else 0.0
    if kind == "template":
        import cv2
        key = cue["template"]
        if key not in cache:
            t = cv2.imread(str(PROFILES_DIR / key) if not Path(key).is_absolute() else key, cv2.IMREAD_GRAYSCALE)
            if t is None:
                raise FileNotFoundError(f"vision template not found: {key}")
            k = W / cue.get("ref_width", 1920)
            cache[key] = cv2.resize(t, (max(4, int(t.shape[1] * k)), max(4, int(t.shape[0] * k))))
        g = cv2.cvtColor(roi, cv2.COLOR_RGB2GRAY)
        t = cache[key]
        if g.shape[0] < t.shape[0] or g.shape[1] < t.shape[1]:
            return 0.0
        best = float(cv2.matchTemplate(g, t, cv2.TM_CCOEFF_NORMED).max())
        return best if best >= cue.get("threshold", 0.75) else 0.0
    raise ValueError(f"unknown vision cue kind {kind!r} (tint|template|change)")


def detect(path, cues, every=0.5):
    out, last, prev, cache = [], {}, None, {}
    for t, img in frames(path, every):
        for i, cue in enumerate(cues):
            s = score(cue, img, prev, cache)
            if s and t - last.get(i, -1e9) >= cue.get("cooldown", 6):
                last[i] = t
                out.append(mk(t, cue.get("type", "custom"), cue.get("label", cue.get("kind")), "vision_detect",
                              min(cue.get("confidence", 0.5), s), 1))
        prev = img
    return out


def collect(rec, cfg, profile):
    cues = profile.get("marker_rules", {}).get("vision_cues", [])
    if not cues or not rec.get("path"):
        return []
    every = cfg.get("markers", {}).get("vision_detect", {}).get("sample_every", 0.5)
    return detect(rec["path"], cues, every)
