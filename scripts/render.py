"""Render an edit_plan.json into a finished MP4 (schema: skills/clipforge/references/edit-plan-schema.md).

Usage:
  py -3 render.py plan.json --preview     # fast low-res check -> <name>_preview.mp4
  py -3 render.py plan.json               # final render
  py -3 render.py plan.json --format 4k   # same edit in another size (youtube, 2k, 4k, shorts, reels, tiktok)
  py -3 render.py plan.json --validate    # validate + print the summary only
  py -3 render.py plan.json --thumbnail-only   # redo <name>.jpg (e.g. after changing thumbnail.text)
  py -3 render.py plan.json --validate --voice   # + speak the narration, print each line's real start-end
"""
import argparse
import functools
import hashlib
import json
import re
import sys
import textwrap
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cf import CFError, MOODS, deep_merge, ff_path, find_font, load_config, load_presets, load_profile, main_guard, output_dir_for, probe, run  # noqa: E402
import music  # noqa: E402
import sfx  # noqa: E402
import tts  # noqa: E402

TTS_CACHE = Path.home() / ".clipforge" / "tts"
TONES_FILE = Path(__file__).resolve().parent / "tones.json"

XFADES = {"cut", "fade", "fadeblack", "fadewhite", "dissolve", "wipeleft", "wiperight", "wipeup", "wipedown",
          "slideleft", "slideright", "slideup", "slidedown", "smoothleft", "smoothright", "circleopen",
          "circleclose", "radial", "pixelize", "zoomin", "hblur", "distance"}
GRADES = {
    "none": "",
    "vivid": "eq=contrast=1.08:saturation=1.35",
    "warm": "colorbalance=rs=0.06:gs=0.02:bs=-0.06:rm=0.04:bm=-0.04,eq=saturation=1.1",
    "cool": "colorbalance=rs=-0.05:bs=0.07:bm=0.04,eq=saturation=1.05",
    "cinematic": "eq=contrast=1.12:saturation=0.9:gamma=0.97,colorbalance=rs=-0.04:bs=0.05:rh=0.05:bh=-0.04",
    "bw": "hue=s=0,eq=contrast=1.1",
}
# size = fraction of the canvas short side; y = position expression; font = profile font key
# text sits at the top or bottom by default; only title cards (plain background) center it
STYLES = {
    "hook":    {"font": "title", "size": 0.075, "pos": "top"},
    "title":   {"font": "title", "size": 0.095, "pos": "top"},
    "caption": {"font": "body", "size": 0.042, "pos": "caption"},
    "callout": {"font": "title", "size": 0.056, "pos": "top", "box": "accent"},
    "step":    {"font": "body", "size": 0.04, "pos": "top-left", "box": "accent"},
    "lower":   {"font": "body", "size": 0.034, "pos": "lower-left", "box": "card_bg"},
}
POSITIONS = {  # (x, y) drawtext expressions
    "top": ("(w-text_w)/2", "h*0.10"),
    "upper": ("(w-text_w)/2", "h*0.24"),
    "center": ("(w-text_w)/2", "(h-text_h)/2"),
    "lower": ("(w-text_w)/2", "h*0.70-text_h/2"),
    "bottom": ("(w-text_w)/2", "h*0.88-text_h"),
    "top-left": ("w*0.05", "h*0.07"),
    "lower-left": ("w*0.05", "h*0.78"),
}
# export sizes: YouTube landscape or Shorts/Reels/TikTok vertical
FORMATS = {"youtube": (1920, 1080), "1080p": (1920, 1080), "2k": (2560, 1440), "1440p": (2560, 1440),
           "4k": (3840, 2160), "2160p": (3840, 2160),
           "vertical": (1080, 1920), "shorts": (1080, 1920), "reels": (1080, 1920), "tiktok": (1080, 1920)}
PLAN_KEYS = {"filmcraft", "format", "source", "output", "preset", "profile", "brand", "title", "settings", "clips", "overlays", "narration",
             "voice", "music", "captions", "analysis", "end_card", "logo", "notes", "auto_callouts", "tone",
             "thumbnail", "story", "share", "sfx", "caption_style"}


# ---------------------------------------------------------------- plan loading & validation

def load_plan(path):
    path = Path(path).resolve()
    try:
        plan = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise CFError(f"cannot read plan {path}: {e}")
    plan["_dir"] = path.parent
    return plan


def abspath(plan, p):
    p = Path(p)
    return p if p.is_absolute() else (plan["_dir"] / p).resolve()


def settings_for(plan):
    presets = load_presets()
    if plan.get("preset") not in presets:
        raise CFError(f"preset must be one of: {', '.join(presets)} (got {plan.get('preset')!r})")
    prof = load_profile(plan.get("profile") or "default", plan.get("brand"))
    s = dict(presets[plan["preset"]])
    if prof.get("color_grade"):
        s["color"] = prof["color_grade"]
    if plan.get("tone"):
        tones = json.loads(TONES_FILE.read_text(encoding="utf-8"))
        if plan["tone"] not in tones:
            raise CFError(f"tone must be one of: {', '.join(tones)} (got {plan['tone']!r})")
        tone = dict(tones[plan["tone"]])
        prof = deep_merge(prof, {"caption_style": tone.pop("caption_style", {})})
        s.update(tone)
    fmt = plan.get("format")
    if fmt:
        if fmt not in FORMATS:
            raise CFError(f"format must be one of: {', '.join(FORMATS)} (got {fmt!r})")
        w, h = FORMATS[fmt]
        if (w > h) != (s["width"] > s["height"]):
            s["fit"] = "blur"  # orientation flipped: fill the frame instead of letterboxing
        s["width"], s["height"] = w, h
    s = deep_merge(s, plan.get("settings") or {})
    s["profile"] = prof
    s["caption_style"] = plan.get("caption_style") or load_config().get("defaults", {}).get("caption_style") or "standard"
    return s


def caption_mode(plan):
    """captions 'auto' -> narration if any, else the analysis transcript if it has one, else none."""
    cap = plan.get("captions", "auto")
    if cap != "auto":
        return cap
    if plan.get("narration"):
        return "narration"
    path = abspath(plan, plan["analysis"]) if plan.get("analysis") else None
    if path and path.is_file() and json.loads(path.read_text(encoding="utf-8")).get("transcript"):
        return "transcript"
    return "none"


def num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def transition_of(clip, s):
    t = clip.get("transition", s["transition"])
    t = {"type": t, "duration": s["transition"].get("duration") or 0.5} if isinstance(t, str) else dict(t)
    if t["type"] == "cut":
        t["duration"] = 0
    return t


def clip_len(c):
    return c["duration"] if "card" in c else (c["out"] - c["in"]) / c.get("speed", 1)


def validate(plan, s):
    """Return (errors, warnings). Also resolves clip sources in place."""
    err, warn = [], []
    for k in plan:
        if k not in PLAN_KEYS and not k.startswith("_"):
            warn.append(f"unknown top-level key '{k}' (ignored)")
    clips = plan.get("clips")
    if not isinstance(clips, list) or not clips:
        return ["'clips' must be a non-empty list"], warn
    probes = {}
    for i, c in enumerate(clips):
        where = f"clips[{i}]"
        if not isinstance(c, dict):
            err.append(f"{where} must be an object")
            continue
        if "card" in c:
            if not isinstance(c["card"], dict) or not str(c["card"].get("text", "")).strip():
                err.append(f"{where}.card needs a non-empty 'text'")
            if not num(c.get("duration")) or not 0.5 <= c["duration"] <= 15:
                err.append(f"{where}.duration must be 0.5-15 s for a card")
        else:
            src = c.get("src") or plan.get("source")
            if not src:
                err.append(f"{where} has no 'src' and the plan has no 'source'")
                continue
            c["src"] = str(abspath(plan, src))
            if c["src"] not in probes:
                try:
                    probes[c["src"]] = probe(c["src"])
                except CFError as e:
                    err.append(f"{where}: {e}")
                    continue
            info = probes[c["src"]]
            c["_has_audio"] = info["has_audio"]
            if not (num(c.get("in")) and num(c.get("out")) and 0 <= c["in"] < c["out"]):
                err.append(f"{where} needs numbers 0 <= in < out (got in={c.get('in')}, out={c.get('out')})")
            elif c["out"] > info["duration"] + 0.05:
                err.append(f"{where}.out={c['out']} is past the end of {Path(c['src']).name} ({info['duration']:.2f}s)")
            if not (num(c.get("speed", 1)) and 0.1 <= c.get("speed", 1) <= 8):
                err.append(f"{where}.speed must be 0.1-8")
            z = c.get("zoom")
            zs = z if isinstance(z, list) else [z] if z is not None else []
            if not (len(zs) <= 2 and all(num(v) and 1 <= v <= 3 for v in zs)):
                err.append(f"{where}.zoom must be a number 1-3 or [from, to] each 1-3")
            pu = c.get("punch")
            if pu is not None and not (isinstance(pu, dict) and num(pu.get("at")) and num(pu.get("zoom", 1.25))
                                       and 1 <= pu.get("zoom", 1.25) <= 3):
                err.append(f"{where}.punch must be {{\"at\": seconds into the clip, \"zoom\": 1-3}}")
            if "shake" in c and not (isinstance(c["shake"], bool) or (num(c["shake"]) and 0 <= c["shake"] <= 1)):
                err.append(f"{where}.shake must be true/false or 0-1")
            cr = c.get("crop")
            if cr is not None and not (isinstance(cr, list) and len(cr) == 4 and all(num(v) and 0 <= v <= 1 for v in cr)
                                       and cr[0] + cr[2] <= 1.001 and cr[1] + cr[3] <= 1.001 and cr[2] > 0 and cr[3] > 0):
                err.append(f"{where}.crop must be [x, y, w, h] as fractions 0-1 of the source frame")
        if i > 0:
            t = transition_of(c, s)
            if t["type"] not in XFADES:
                err.append(f"{where}.transition '{t['type']}' unknown (use: {', '.join(sorted(XFADES))})")
            elif "_has_audio" in c or "card" in c:
                try:
                    shortest = min(clip_len(c), clip_len(clips[i - 1]))
                    if t["duration"] >= shortest:
                        err.append(f"{where}.transition duration {t['duration']}s must be shorter than both clips ({shortest:.2f}s)")
                except (KeyError, TypeError, ZeroDivisionError):
                    pass
    if err:
        return err, warn

    for key in ("overlays", "narration"):
        for i, o in enumerate(plan.get(key) or []):
            where = f"{key}[{i}]"
            if not str(o.get("text", "")).strip():
                err.append(f"{where}.text is empty")
            if key == "overlays":
                if o.get("style", "caption") not in STYLES:
                    err.append(f"{where}.style must be one of: {', '.join(STYLES)}")
                if o.get("position") and o["position"] not in POSITIONS:
                    err.append(f"{where}.position must be one of: {', '.join(POSITIONS)}")
            if "clip" in o:
                if not (isinstance(o["clip"], int) and 0 <= o["clip"] < len(clips)):
                    err.append(f"{where}.clip must be a clip index 0-{len(clips) - 1}")
                if not num(o.get("at", 0)) or o.get("at", 0) < 0:
                    err.append(f"{where}.at must be >= 0")
            elif not num(o.get("start")) or o["start"] < 0:
                err.append(f"{where} needs 'start' (seconds) or 'clip' + 'at'")
            if key == "overlays" and "end" in o and not (num(o["end"]) and num(o.get("start")) and o["end"] > o["start"]):
                err.append(f"{where}.end must be after start")

    m = plan.get("music", "default")
    if isinstance(m, str) and m not in MOODS and m != "default":
        err.append(f"music mood '{m}' unknown (use: {', '.join(MOODS)})")
    if isinstance(m, dict):
        if m.get("mood") and m["mood"] not in MOODS:
            err.append(f"music.mood '{m['mood']}' unknown (use: {', '.join(MOODS)})")
        if m.get("track") and not abspath(plan, m["track"]).is_file():
            err.append(f"music.track not found: {m['track']}")
        for k in ("start", "drop_at", "volume"):
            if k in m and not (num(m[k]) and m[k] >= 0):
                err.append(f"music.{k} must be a number >= 0")
    cap = plan.get("captions", "auto")
    if cap not in ("auto", "none", "transcript", "narration") and not (str(cap).lower().endswith(".srt") and abspath(plan, cap).is_file()):
        err.append("captions must be 'auto', 'none', 'transcript', 'narration' or an existing .srt path")
    if s["caption_style"] not in ("standard", "accessible"):
        err.append("caption_style must be 'standard' or 'accessible'")
    if s["fit"] not in ("crop", "pad", "blur") or s.get("color", "none") not in GRADES:
        err.append(f"settings.fit must be crop/pad/blur and settings.color one of: {', '.join(GRADES)}")

    total = sum(clip_len(c) for c in clips) - sum(transition_of(c, s)["duration"] for c in clips[1:])
    if total > s["max_duration"]:
        warn.append(f"total {total:.1f}s is over the {plan['preset']} limit of {s['max_duration']}s")
    if s.get("hook_seconds") and not any(o.get("style") == "hook" for o in plan.get("overlays") or []):
        warn.append(f"{plan['preset']} expects a 'hook' overlay in the first {s['hook_seconds']}s")
    th = plan.get("thumbnail", {})
    if th is not False and not (isinstance(th, dict) and (num(th.get("at", 0)) and th.get("at", 0) >= 0)
                                and isinstance(th.get("text", ""), str) and isinstance(th.get("bake", False), bool)):
        err.append('thumbnail must be false or {"at": seconds >= 0, "text": str, "bake": true/false}')
    story = plan.get("story")
    if story is not None:
        if not (isinstance(story, dict) and all(k in story for k in STORY_KEYS)
                and all(strs(story[k]) if k == "moments" else isinstance(story[k], str) and story[k].strip()
                        for k in STORY_KEYS)):
            err.append('story must be {"angle", "hook", "outro": non-empty strings, "moments": [non-empty strings]}')
    elif plan["preset"] != "montage":
        warn.append("no 'story': write the story first (angle, hook, moments, outro), then pick clips that tell it")
    fx = plan.get("sfx", True)
    if not isinstance(fx, bool) and not (isinstance(fx, list) and all(
            isinstance(e, dict) and (e.get("role") in sfx.ROLES or (isinstance(e.get("file"), str)
                                                                    and abspath(plan, e["file"]).is_file()))
            and ((num(e.get("t")) and e["t"] >= 0) or (isinstance(e.get("clip"), int) and 0 <= e["clip"] < len(clips)
                                                       and num(e.get("at", 0)) and e.get("at", 0) >= 0))
            and num(e.get("volume", 0.6)) and e.get("volume", 0.6) >= 0 for e in fx)):
        err.append(f'sfx must be true/false or a list of {{"role": {"|".join(sfx.ROLES)} or "file", '
                   '"t" or "clip"+"at", "volume"}')
    sh = plan.get("share")
    if sh is not None and not (isinstance(sh, dict) and all(strs(sh[k]) for k in ("titles", "hashtags") if k in sh)
                               and all(isinstance(sh[k], str) for k in ("description", "post", "tiktok") if k in sh)):
        err.append('share must be {"titles": [str], "description": str, "hashtags": [str], "post": str, "tiktok": str}')
    return err, warn


STORY_KEYS = ("angle", "hook", "moments", "outro")


def strs(v):
    return isinstance(v, list) and bool(v) and all(isinstance(x, str) and x.strip() for x in v)


# ---------------------------------------------------------------- segments

def atempo(speed):
    parts = []
    while speed > 2:
        parts.append("atempo=2")
        speed /= 2
    while speed < 0.5:
        parts.append("atempo=0.5")
        speed /= 0.5
    return ",".join(parts + [f"atempo={speed:.4f}"])


def text_layout(o, s, W, H):
    """(px, lines, accessible) for an overlay: its size, case and line wrapping, as drawn on a WxH canvas."""
    st = STYLES[o.get("style", "caption")]
    px = max(8, round(min(W, H) * st["size"] * s.get("text_scale", 1) * o.get("scale", 1)))
    text = o["text"]
    cs = s["profile"].get("caption_style", {})
    case = cs.get("case") or ("upper" if cs.get("uppercase") else "none")
    if o.get("style") in ("caption", "hook") and case != "none":
        text = text.upper() if case == "upper" else text.lower()
    acc = o.get("style", "caption") == "caption" and s.get("caption_style") == "accessible"
    base = px
    if acc:
        px = round(px * 1.4)

    def wrap(px):
        width_chars = max(8, int(W * 0.88 / (px * 0.55)))
        return [ln for para in text.split("\n") for ln in (textwrap.wrap(para, width_chars) or [""])]
    lines = wrap(px)
    while acc and len(lines) > 2 and px > base:  # accessible: at most 2 lines, shrinking back toward standard size
        px = max(base, round(px * 0.92))
        lines = wrap(px)
    return px, lines, acc


def pos_name(o, W, H):
    """The POSITIONS key an overlay sits at: its own, else its style's (captions sit higher on vertical video)."""
    pos = STYLES[o.get("style", "caption")]["pos"]
    return o.get("position") or ("lower" if pos == "caption" and H > W else "bottom" if pos == "caption" else pos)


def text_filter(o, s, W, H, work, n):
    """drawtext for one overlay dict {text, style, position?, start?, end?}."""
    prof = s["profile"]
    st = STYLES[o.get("style", "caption")]
    px, lines, acc = text_layout(o, s, W, H)
    tf = f"txt_{n}.txt"
    (work / tf).write_text("\n".join(lines), encoding="utf-8", newline="\n")  # drawtext treats \r as a 2nd line break
    role = o.get("font") or st["font"]
    font = find_font(prof.get("fonts", {}).get(role) or role)
    colors = prof.get("colors", {})
    x, y = POSITIONS[pos_name(o, W, H)]
    parts = [f"fontfile={ff_path(font)}", f"textfile={tf}", "expansion=none", "text_align=C",
             f"fontsize={px}", f"fontcolor={'0xFFFF00' if acc else hexcol(colors.get('text', '#FFFFFF'))}",
             f"line_spacing={round(px * 0.15)}", f"x={x}", f"y={y}"]
    if acc:
        parts += ["box=1", "boxcolor=0x000000@1.0", f"boxborderw={round(px * 0.3)}"]
    elif st.get("box"):
        parts += ["box=1", f"boxcolor={hexcol(colors.get(st['box'], '#000000'))}@0.85", f"boxborderw={round(px * 0.35)}"]
    else:
        ow = prof.get("caption_style", {}).get("outline", 3)
        parts += [f"borderw={max(1, round(ow * px / 60))}", f"bordercolor={hexcol(colors.get('outline', '#000000'))}"]
    if "start" in o:
        a, b = o["start"], o["end"]
        f = min(0.15, (b - a) / 4)
        parts += [f"enable='between(t,{a:.3f},{b:.3f})'",
                  f"alpha='min(1,min((t-{a:.3f})/{f:.3f},({b:.3f}-t)/{f:.3f}))'"]
    return "drawtext=" + ":".join(parts)


def hexcol(c):
    return "0x" + c.lstrip("#") if c.startswith("#") else c


@functools.cache
def has_nvenc():
    """NVENC works and no other app (Instant Replay, Steam recording, OBS) is encoding: shared, it runs ~20x slower."""
    try:
        busy = run(["nvidia-smi", "--query-gpu=encoder.stats.sessionCount", "--format=csv,noheader"]).stdout.split()
        if any(n.isdigit() and int(n) > 0 for n in busy):
            return False
    except (CFError, OSError):
        pass  # no nvidia-smi: rely on the test encode
    try:
        run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=s=256x256:d=0.1", "-c:v", "h264_nvenc", "-f", "null", "-"])
        return True
    except CFError:
        return False


def venc(s, crf, x264_preset):
    """NVIDIA GPU encoder when it works (settings encoder "cpu" forces libx264), else libx264."""
    if s.get("encoder", "auto") != "cpu" and has_nvenc():
        return ["-c:v", "h264_nvenc", "-preset", "p5", "-tune", "hq", "-rc", "vbr", "-cq", str(crf), "-b:v", "0"]
    return ["-c:v", "libx264", "-preset", x264_preset, "-crf", str(crf)]


def render_segment(c, i, s, W, H, fps, work, preview):
    out = work / f"seg_{i:03d}.mkv"
    enc = [*(venc(s, 28, "ultrafast") if preview else venc(s, 14, "veryfast")),
           "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", "-ar", "48000", "-ac", "2"]
    dur = clip_len(c)
    if "card" in c:
        card = c["card"]
        bg = hexcol(card.get("bg") or s["profile"].get("colors", {}).get("card_bg", "#000000"))
        texts = [text_filter({"text": card["text"], "style": "title", "position": "center"},
                             s, W, H, work, f"c{i}a")]
        if card.get("sub"):
            texts[0] = texts[0].replace("y=(h-text_h)/2", "y=h*0.40-text_h") if "y=(h-text_h)/2" in texts[0] else texts[0]
            texts.append(text_filter({"text": card["sub"], "style": "caption", "position": "center"}, s, W, H, work, f"c{i}b")
                         .replace("y=(h-text_h)/2", "y=h*0.46"))
        vf = ",".join(texts) + ",fade=t=in:d=0.25,fade=t=out:st={:.3f}:d=0.25".format(max(0, dur - 0.25))
        run(["ffmpeg", "-f", "lavfi", "-i", f"color=c={bg}:s={W}x{H}:r={fps}", "-f", "lavfi",
             "-i", "anullsrc=r=48000:cl=stereo", "-filter_complex", f"[0:v]{vf},format=yuv420p,setsar=1[v]",
             "-map", "[v]", "-map", "1:a", "-t", f"{dur:.3f}", *enc, out.name], cwd=work)
        return out

    speed = c.get("speed", 1)
    v = []
    if c.get("crop"):
        x, y, w, h = c["crop"]
        v.append(f"crop=trunc(iw*{w}/2)*2:trunc(ih*{h}/2)*2:iw*{x}:ih*{y}")
    v.append(f"setpts=(PTS-STARTPTS)/{speed}")
    v.append(f"fps={fps}")
    fit = c.get("fit", s["fit"])
    if fit == "crop":
        v.append(f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}")
    elif fit == "pad":
        v.append(f"scale={W}:{H}:force_original_aspect_ratio=decrease,pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:color=black")
    else:  # blur: sharp fitted frame over a blurred, zoomed copy of itself
        v.append(f"split[bg0][fg0];[bg0]scale={W // 4}:{H // 4}:force_original_aspect_ratio=increase,crop={W // 4}:{H // 4},"
                 f"boxblur=10:2,scale={W}:{H}[bg];[fg0]scale={W}:{H}:force_original_aspect_ratio=decrease[fg];"
                 f"[bg][fg]overlay=(W-w)/2:(H-h)/2")
    z = c.get("zoom", s.get("zoom", 1))
    ramp = isinstance(z, list) and len(z) == 2 and z[0] != z[1]
    zexpr = f"{z[0]}+({z[1]}-{z[0]})*min(it/{dur:.3f},1)" if ramp else str(z[0] if isinstance(z, list) else z)
    if c.get("punch"):  # instant zoom-in from `at` seconds (kills)
        zexpr = f"({zexpr})*if(gte(it,{c['punch']['at']:.3f}),{c['punch'].get('zoom', 1.25)},1)"
    if ramp or c.get("punch"):
        # shortcut: zoompan rounds x/y to whole pixels, so very slow ramps can shimmer slightly; fine for punch-ins.
        v.append(f"zoompan=z='{zexpr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={fps}")
    elif float(zexpr) > 1:
        v.append(f"scale=trunc({W}*{zexpr}/2)*2:trunc({H}*{zexpr}/2)*2,crop={W}:{H}")
    if c.get("shake"):
        amp = 0.04 * (1 if c["shake"] is True else c["shake"])
        k = 1 + 2 * amp
        v.append(f"scale=trunc({W}*{k}/2)*2:trunc({H}*{k}/2)*2,"
                 f"crop={W}:{H}:x='(iw-ow)/2*(1+sin(t*31))':y='(ih-oh)/2*(1+sin(t*27+1.3))'")
    grade = GRADES[c.get("color", s.get("color", "none"))]
    if grade:
        v.append(grade)
    v.append("format=yuv420p,setsar=1")
    graph = "[0:v]" + ",".join(v) + "[v]"
    args = ["ffmpeg", "-ss", f"{c['in']:.3f}", "-t", f"{c['out'] - c['in']:.3f}", "-i", c["src"]]
    if c["_has_audio"] and not c.get("mute"):
        graph += f";[0:a]asetpts=PTS-STARTPTS,{atempo(speed)},aformat=sample_rates=48000:channel_layouts=stereo,apad[a]"
        amap = "[a]"
    else:
        args += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
        amap = "1:a"
    run(args + ["-filter_complex", graph, "-map", "[v]", "-map", amap, "-t", f"{dur:.3f}", *enc, out.name], cwd=work)
    return out


# ---------------------------------------------------------------- timeline, captions, audio

def timeline(clips, seg_durs, s):
    """Start time of each clip on the output timeline, plus total length (transitions overlap clips)."""
    starts, acc = [], 0.0
    for i, (c, d) in enumerate(zip(clips, seg_durs)):
        t = transition_of(c, s)["duration"] if i else 0
        starts.append(acc - t)
        acc += d - t
    return starts, acc


def place(items, starts, total, default_len=None):
    """Turn clip-relative {clip, at, dur} or absolute {start, end} items into absolute start/end, clamped."""
    out = []
    for o in items:
        o = dict(o)
        if "clip" in o:
            o["start"] = starts[o["clip"]] + o.get("at", 0)
            if "dur" in o:
                o["end"] = o["start"] + o["dur"]
        if "end" not in o and default_len is not None:
            o["end"] = o["start"] + default_len
        if "end" in o:
            o["end"] = min(o["end"], total)
        if o["start"] < total:
            out.append(o)
    return out


def chunks(words, n):
    return [words[i:i + n] for i in range(0, len(words), n)]


def transcript_captions(plan, clips, starts, s):
    path = abspath(plan, plan["analysis"]) if plan.get("analysis") else None
    if not path or not path.is_file():
        raise CFError("captions='transcript' needs 'analysis' pointing at an analysis.json made with analyze.py --transcribe")
    an = json.loads(path.read_text(encoding="utf-8"))
    segs = an.get("transcript") or []
    if not segs:
        raise CFError(f"{path} has no transcript; rerun analyze.py with --transcribe")
    n = s.get("caption_words") or 0
    units = []
    for seg in segs:
        if n and seg.get("words"):
            for g in chunks(seg["words"], n):
                units.append((g[0]["start"], g[-1]["end"], " ".join(w["word"].strip() for w in g)))
        else:
            units.append((seg["start"], seg["end"], seg["text"].strip()))
    caps = []
    for c, t0 in zip(clips, starts):
        if "card" in c or Path(c["src"]) != Path(an["source"]):
            continue
        sp = c.get("speed", 1)
        for a, b, text in units:
            if b > c["in"] and a < c["out"]:
                caps.append({"text": text, "style": "caption",
                             "start": t0 + (max(a, c["in"]) - c["in"]) / sp, "end": t0 + (min(b, c["out"]) - c["in"]) / sp})
    return caps


def narration_captions(lines, s):
    n = s.get("caption_words") or 7
    caps = []
    for ln in lines:
        words = ln["text"].split()
        groups = chunks(words, n)
        t, per = ln["start"], ln["dur"] / max(1, len(words))
        for g in groups:
            caps.append({"text": " ".join(g), "style": "caption", "start": t, "end": t + per * len(g)})
            t += per * len(g)
    return caps


def srt_captions(path):
    def sec(ts):
        h, m, rest = ts.replace(",", ".").split(":")
        return int(h) * 3600 + int(m) * 60 + float(rest)
    caps = []
    for block in re.split(r"\n\s*\n", Path(path).read_text(encoding="utf-8-sig").strip()):
        lines = block.strip().splitlines()
        for j, ln in enumerate(lines):
            if "-->" in ln:
                a, b = [x.strip().split()[0] for x in ln.split("-->")]
                caps.append({"text": "\n".join(lines[j + 1:]), "style": "caption", "start": sec(a), "end": sec(b)})
                break
    return caps


def voice_lines(lines, total, voice, log):
    """Synthesize each line (cached by content in ~/.clipforge/tts), return lines with dur + wav; warn on overlaps."""
    engine, vname, speed = voice
    TTS_CACHE.mkdir(parents=True, exist_ok=True)
    placed = []
    for ln in lines:
        key = hashlib.sha1(f"{engine}|{vname}|{speed}|{ln['text']}".encode()).hexdigest()[:12]
        wav = TTS_CACHE / f"tts_{key}.wav"
        dur = probe(wav)["duration"] if wav.is_file() else tts.synthesize(ln["text"], wav, engine, vname, speed)
        placed.append(dict(ln, dur=dur, wav=wav))
    for a, b in zip(placed, placed[1:]):
        if a["start"] + a["dur"] > b["start"] + 0.05:
            log(f"warning: narration '{a['text'][:30]}...' ({a['dur']:.1f}s) overlaps the next line; move the next start to >= {a['start'] + a['dur']:.1f}")
    if placed and placed[-1]["start"] + placed[-1]["dur"] > total:
        log(f"warning: last narration line runs past the end ({placed[-1]['start'] + placed[-1]['dur']:.1f}s > {total:.1f}s) and is cut")
    return placed


def build_narration(lines, total, work, voice, log):
    """Voice the lines and mix them onto one track: (narration.wav or None, lines with start+dur)."""
    if not lines:
        return None, []
    placed = voice_lines(lines, total, voice, log)
    inputs, mix = [], []
    for i, ln in enumerate(placed):
        ms = int(ln["start"] * 1000)
        inputs += ["-i", str(ln["wav"])]
        mix.append(f"[{i}:a]adelay={ms}|{ms}[n{i}]")
    graph = ";".join(mix) + ";" + "".join(f"[n{i}]" for i in range(len(placed))) + \
        f"amix=inputs={len(placed)}:normalize=0,apad,atrim=0:{total:.3f}[out]"
    run(["ffmpeg", *inputs, "-filter_complex", graph, "-map", "[out]", "-ar", "48000", "-ac", "2", "narration.wav"], cwd=work)
    return work / "narration.wav", placed


def sfx_events(plan, s, clips, starts, total, texts, drop_at):
    """Auto effects (if the preset/tone has auto_sfx and the plan doesn't say sfx: false) plus the plan's manual ones."""
    fx = plan.get("sfx", True)
    if fx is False:
        return []
    out = []
    if s.get("auto_sfx"):
        trans = [transition_of(c, s) if i else {"type": "cut", "duration": 0} for i, c in enumerate(clips)]
        hits = [t0 + c["punch"]["at"] for c, t0 in zip(clips, starts) if c.get("punch")]
        hits += [t0 for c, t0 in zip(clips, starts) if "card" in c]  # title cards land with an impact
        out = sfx.events(clips, starts, trans, hits, [o for o in texts if o.get("kind")], texts, s, drop_at)
    for i, e in enumerate(fx if isinstance(fx, list) else []):
        t = e["t"] if "t" in e else starts[e["clip"]] + e.get("at", 0)
        f = abspath(plan, e["file"]) if e.get("file") else sfx.pick(e["role"], 1, seed=i)[0]
        out.append({"t": t, "role": e.get("role", "manual"), "file": f, "volume": e.get("volume", s.get("sfx_volume", 0.6))})
    return sorted((e for e in out if 0 <= e["t"] < total), key=lambda e: e["t"])


def build_sfx(events, total, work):
    """Mix the effects onto one track (sfx.wav): one input per distinct file, split to each use, delayed into place."""
    if not events:
        return None
    files = sorted({str(e["file"]) for e in events})
    inputs, g, labels = [], [], []
    for k, f in enumerate(files):
        inputs += ["-i", f]
        uses = [e for e in events if str(e["file"]) == f]
        g.append(f"[{k}:a]aformat=sample_rates=48000:channel_layouts=stereo,asplit={len(uses)}"
                 + "".join(f"[f{k}_{j}]" for j in range(len(uses))))
        for j, e in enumerate(uses):
            ms = int(e["t"] * 1000)
            g.append(f"[f{k}_{j}]adelay={ms}|{ms},volume={e['volume']}[e{k}_{j}]")
            labels.append(f"[e{k}_{j}]")
    g.append("".join(labels) + f"amix=inputs={len(labels)}:normalize=0,apad,atrim=0:{total:.3f}[out]")
    run(["ffmpeg", *inputs, "-filter_complex", ";".join(g), "-map", "[out]", "-ar", "48000", "-ac", "2", "sfx.wav"], cwd=work)
    return work / "sfx.wav"


# ---------------------------------------------------------------- final pass

def analysis_markers(plan):
    """(analysed source path, markers) from the plan's analysis.json, or (None, [])."""
    if not plan.get("analysis"):
        return None, []
    path = abspath(plan, plan["analysis"])
    if not path.is_file():
        raise CFError(f"analysis not found: {path}")
    an = json.loads(path.read_text(encoding="utf-8"))
    return Path(an["source"]), an.get("markers", [])


def clip_markers(c, src, marks):
    """Markers inside a source clip, as (seconds into the clip on the output timeline, marker)."""
    if "card" in c or src is None or Path(c["src"]) != src:
        return []
    return [((m["time_s"] - c["in"]) / c.get("speed", 1), m) for m in marks
            if c["in"] <= m["time_s"] <= c["out"] and "end_s" not in m]


def auto_punch(clips, src, marks):
    """Punch-in zoom at the first kill of clips that set no zoom themselves."""
    for c in clips:
        kills = [t for t, m in clip_markers(c, src, marks) if m["type"] == "kill"]
        if kills and "zoom" not in c and "punch" not in c:
            c["punch"] = {"at": round(max(0.0, kills[0] - 0.15), 3), "zoom": 1.25}


def auto_callouts(clips, starts, src, marks, s, types):
    """Callout overlays for kill / death / achievement markers inside the clips; kills within 10 s make a streak."""
    words = s["profile"].get("marker_callouts", {})
    out, last_kill, streak = [], None, 0
    for c, t0 in zip(clips, starts):
        for t, m in clip_markers(c, src, marks):
            if m["type"] not in types or not words.get(m["type"]):
                continue
            text = words[m["type"]]
            if m["type"] == "kill":
                streak = streak + 1 if last_kill is not None and m["time_s"] - last_kill <= 10 else 1
                last_kill = m["time_s"]
                if streak > 1 and words.get("streak"):
                    text = words["streak"].format(n=streak)
            out.append({"text": text, "style": "callout", "start": t0 + t, "end": t0 + t + 1.3,
                        "kind": "streak" if m["type"] == "kill" and streak > 1 else m["type"],
                        **({"font": "symbol"} if any(ord(ch) > 0x2000 for ch in text) else {})})
    return out


def beat_sync(clips, beats, s):
    """Shorten each source clip so its cut lands on the last beat before its natural end (montage)."""
    acc = 0.0
    for i, c in enumerate(clips):
        start = acc - (transition_of(c, s)["duration"] if i else 0)
        length = clip_len(c)
        if "card" not in c:
            ok = [b for b in beats if start + max(0.8, length * 0.5) <= b <= start + length]
            if ok:
                length = ok[-1] - start
                c["out"] = round(c["in"] + length * c.get("speed", 1), 3)
        acc = start + length


def music_choice(plan, s):
    """(track path or None, mood) the render will use."""
    m = plan.get("music", "default")
    if not m:
        return None, None
    m = {"mood": m} if isinstance(m, str) else dict(m)
    if m.get("track"):
        return abspath(plan, m["track"]), m.get("mood")
    mood = m.get("mood", "default")
    if mood == "default":
        mood = s.get("music_mood") or s["profile"].get("music_moods", {}).get(plan["preset"], "chill")
    return music.pick_track(mood, seed=plan.get("title") or plan.get("source")), mood


def default_output(plan, preset):
    first = plan.get("source") or next(c["src"] for c in plan["clips"] if "src" in c)
    src = Path(first)
    name = re.sub(r"[^\w\-]+", "_", plan.get("title") or src.stem).strip("_") or "clipforge"
    brand = f"_{plan['brand']}" if plan.get("brand") else ""
    fmt = f"_{plan['format']}" if plan.get("format") else ""
    return output_dir_for(src) / f"{name}_{preset}{brand}{fmt}.mp4"


def latest(path):
    """The newest existing render of `path`: the highest <stem>_N that unique() made, else `path` itself."""
    path = Path(path)
    sibs = [(int(m.group(1)), f) for f in path.parent.glob(f"{path.stem}_*{path.suffix}")
            if (m := re.fullmatch(re.escape(path.stem) + r"_(\d+)", f.stem))]
    return max(sibs)[1] if sibs else path


def unique(path):
    path, n = Path(path), 2
    stem = path.stem
    while path.exists():
        path = path.with_name(f"{stem}_{n}{path.suffix}")
        n += 1
    return path


def summary(plan, s, clips, durs, starts, total, warnings):
    p = s["profile"]
    lines = [f"Plan: {plan['preset']} | profile {p.get('name')}{' / ' + plan['brand'] if plan.get('brand') else ''} | "
             f"{s['width']}x{s['height']}@{s['fps']} | color {s.get('color')} | total {total:.1f}s"]
    st = plan.get("story")
    if st:
        lines[:0] = [f"Story: {st['angle']}", f"  hook: {st['hook']}", *(f"  - {m}" for m in st["moments"]),
                     f"  outro: {st['outro']}"]
    for i, (c, d, t) in enumerate(zip(clips, durs, starts)):
        tr = transition_of(c, s) if i else {"type": "-", "duration": 0}
        if "card" in c:
            what = f"CARD \"{c['card']['text'][:40]}\""
        else:
            fx = [f"x{c.get('speed', 1)}" if c.get("speed", 1) != 1 else "", f"zoom {c['zoom']}" if c.get("zoom") else "",
                  "shake" if c.get("shake") else "", "mute" if c.get("mute") else ""]
            what = f"{Path(c['src']).name} {c['in']:.2f}-{c['out']:.2f} {' '.join(f for f in fx if f)}"
        lines.append(f"  [{i}] @{t:6.2f}s  {d:5.2f}s  {tr['type']:<10} {what}")
    for o in plan.get("overlays") or []:
        lines.append(f"  text[{o.get('style', 'caption')}] \"{o['text'][:50]}\"")
    for n in plan.get("narration") or []:
        lines.append(f"  voice: \"{n['text'][:60]}\"")
    m = plan.get("music", "default")
    cap = plan.get("captions", "auto")
    lines.append(f"  music: {m}  captions: {cap}" + (f" ({caption_mode(plan)})" if cap == "auto" else "")
                 + ("  caption_style: accessible" if s["caption_style"] == "accessible" else ""))
    lines += [f"  warning: {w}" for w in warnings]
    return "\n".join(lines)


POSTER_TYPES = ("kill", "death", "achievement")


def pick_thumbnail_time(clips, starts, durs, transitions, marks_by_clip, at=None):
    """Poster frame: explicit `at`, else the first kill/death/achievement + 0.4 s, else the middle of the longest clip.
    Kept inside a source clip, 0.3 s clear of its ends and of transitions. Returns (t, warning or None)."""
    src = [i for i, c in enumerate(clips) if "card" not in c]
    if not src:
        return 0.0, "no source clips: thumbnail is the first frame"
    outgoing = [t["duration"] for t in transitions[1:]] + [0]
    zones = [(starts[i] + transitions[i]["duration"] + 0.3, starts[i] + durs[i] - outgoing[i] - 0.3) for i in src]
    zones = [(a, b) for a, b in zones if a <= b]

    def safe(t):
        return min((min(max(t, a), b) for a, b in zones), key=lambda x: abs(x - t)) if zones else t

    longest = max(src, key=lambda i: durs[i])
    mid = starts[longest] + durs[longest] / 2
    if at is not None:
        t = safe(at) if zones else mid
        return t, None if abs(t - at) < 1e-9 else f"thumbnail.at {at:.2f}s is on a card or transition; using {t:.2f}s"
    hits = [t0 + t for t0, ms in zip(starts, marks_by_clip) for t, m in ms if m["type"] in POSTER_TYPES]
    return safe(min(hits) + 0.4 if hits else mid), None


def write_thumbnail(video, t, out_jpg, text, s, work):
    """Full-res frame at t as a JPEG, with optional text (title font, accent box)."""
    vf = []
    if text:
        info = probe(video)
        vf = ["-vf", text_filter({"text": text, "style": "callout", "scale": 2.2, "position": "lower"},
                                 s, info["width"], info["height"], work, "thumb")]
    run(["ffmpeg", "-ss", f"{t:.3f}", "-i", str(video), *vf, "-frames:v", "1", "-q:v", "2", str(out_jpg)], cwd=work)


def nb_frames(video):
    return run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=nb_frames",
                "-of", "csv=p=0", str(video)]).stdout.strip()


def bake_poster(video, poster, enc, work):
    """Re-encode with the poster as frame 0 (audio copied); replace the video only if frames and length match."""
    tmp = video.with_name(video.stem + ".tmp.mp4")
    run(["ffmpeg", "-i", str(video), "-i", str(poster), "-filter_complex", "[0:v][1:v]overlay=enable='eq(n,0)'[v]",
         "-map", "[v]", "-map", "0:a?", *enc, "-pix_fmt", "yuv420p", "-c:a", "copy",
         "-movflags", "+faststart", str(tmp)], cwd=work)
    if nb_frames(tmp) != nb_frames(video) or abs(probe(tmp)["duration"] - probe(video)["duration"]) > 0.05:
        tmp.unlink()
        raise CFError(f"baking the thumbnail changed the video length; kept the original: {video}")
    tmp.replace(video)


def bakes(th, total):
    """Bake the poster as frame 0? Asked for, or by default up to 180 s (a long video would double its encode)."""
    return th.get("bake", total <= 180)


def thumbnail(out, plan, s, clips, starts, durs, total, marks_by_clip, work, enc, log, bake_ok=True):
    """<name>.jpg next to the video; bake it as frame 0 when asked, or by default for videos up to 180 s."""
    th = plan.get("thumbnail") or {}
    trans = [transition_of(c, s) if i else {"type": "cut", "duration": 0} for i, c in enumerate(clips)]
    t, w = pick_thumbnail_time(clips, starts, durs, trans, marks_by_clip, th.get("at"))
    if w:
        log(f"warning: {w}")
    jpg = out.with_suffix(".jpg")
    bake = bake_ok and bakes(th, total)
    if bake:
        write_thumbnail(out, t, work / "poster.jpg", None, s, work)  # no text, so frame 0 matches the video
        bake_poster(out, work / "poster.jpg", enc, work)
    write_thumbnail(out, t, jpg, th.get("text"), s, work)
    why = "baked" if bake else "jpg only: video > 180 s" if bake_ok and total > 180 and "bake" not in th else "jpg only"
    log(f"thumbnail: {t:.2f}s ({why})")


def chapters(clips, starts, total, marks_by_clip, story):
    """YouTube chapters: (0, "Intro"), then markers >= 10 s apart and >= 10 s before the end; [] unless 3 fit."""
    moments = (story or {}).get("moments") or []
    out = [(0.0, "Intro")]
    for t, m in sorted(((t0 + t, m) for t0, ms in zip(starts, marks_by_clip) for t, m in ms), key=lambda x: x[0]):
        if t - out[-1][0] >= 10 and total - t >= 10:
            k = len(out) - 1
            out.append((t, m.get("label") or (moments[k] if k < len(moments) else m["type"].title())))
    return out if len(out) >= 3 else []


def mmss(t):
    t = int(t)
    return f"{t // 3600}:{t // 60 % 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"


def write_share(out_mp4, plan, chapters, music_credit):
    """<name>.share.md next to the video: titles, description (+ chapters, music credit), hashtags, posts, files."""
    out_mp4 = Path(out_mp4)
    sh = plan.get("share") or {}
    tags = ["#" + h.lstrip("#") for h in sh.get("hashtags") or []]
    L = [f"# {out_mp4.stem}", "", "## Titles"]
    if sh.get("titles"):
        L += [f"- {t}" + (f"  (warning: {len(t)} chars, YouTube cuts at 70)" if len(t) > 70 else "") for t in sh["titles"]]
    else:
        L.append("(titles weren't written: add `share` to the plan and re-render)")
    L += ["", "## Description", ""]
    if sh.get("description"):
        L += [sh["description"], ""]
    if tags:
        L += [" ".join(tags[:3]), ""]  # YouTube shows the first 3 description hashtags above the title
    if chapters:
        L += ["Chapters:"] + [f"{mmss(t)} {label}" for t, label in chapters] + [""]
    if music_credit:
        L += [music_credit, ""]
    L += ["## Hashtags", "", " ".join(tags[:15]) + ("  (YouTube ignores all hashtags past 15)" if len(tags) > 15 else ""), ""]
    credit = f"\n{music_credit}" if music_credit else ""  # CC BY: every upload needs it, not just YouTube
    post = sh.get("post", "") + credit
    L += ["## Post", "", post + (f"  (warning: {len(post)} chars, over 280)" if len(post) > 280 else ""), ""]
    L += ["## TikTok/Reels caption", "", (sh.get("tiktok") + credit if sh.get("tiktok") else post), ""]
    L += ["## Files", ""] + [f"- {f.name}" for f in (out_mp4, out_mp4.with_suffix(".jpg"), out_mp4.with_suffix(".srt"))
                            if f.exists()]
    path = out_mp4.with_name(out_mp4.stem + ".share.md")
    path.write_text("\n".join(L) + "\n", encoding="utf-8")
    return path


def srt_time(t):
    ms = round(t * 1000)
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def write_srt(caps, path):
    caps = sorted(caps, key=lambda c: c["start"])
    Path(path).write_text("\n".join(f"{k}\n{srt_time(c['start'])} --> {srt_time(c['end'])}\n{c['text']}\n"
                                   for k, c in enumerate(caps, 1)), encoding="utf-8")


OTIO_COLORS = {"kill": "RED", "death": "PURPLE", "achievement": "YELLOW", "manual": "GREEN", "highlight": "CYAN",
               "chat": "BLUE", "custom": "ORANGE"}


def write_otio(path, clips, durs, starts, fps, s, audio_files, tl_marks=()):
    """OpenTimelineIO timeline of the cut (for FilmCraft or any NLE). Cards become gaps; speed as LinearTimeWarp;
    markers inside the clips become timeline markers on V1."""
    def rt(sec):
        return {"OTIO_SCHEMA": "RationalTime.1", "value": round(sec * fps), "rate": fps}

    def rng(a, d):
        return {"OTIO_SCHEMA": "TimeRange.1", "start_time": rt(a), "duration": rt(d)}

    items = []
    for i, (c, d) in enumerate(zip(clips, durs)):
        if i:
            t = transition_of(c, s)
            if t["duration"]:
                items.append({"OTIO_SCHEMA": "Transition.1", "name": t["type"], "transition_type": "SMPTE_Dissolve",
                              "in_offset": rt(t["duration"] / 2), "out_offset": rt(t["duration"] / 2), "metadata": {}})
        if "card" in c:
            items.append({"OTIO_SCHEMA": "Gap.1", "name": c["card"]["text"][:40], "source_range": rng(0, d),
                          "effects": [], "markers": [], "metadata": {}})
            continue
        sp = c.get("speed", 1)
        items.append({"OTIO_SCHEMA": "Clip.1", "name": f"{Path(c['src']).stem} {c['in']:.1f}", "metadata": {},
                      "source_range": rng(c["in"], d), "markers": [],
                      "effects": [{"OTIO_SCHEMA": "LinearTimeWarp.1", "name": "speed", "effect_name": "LinearTimeWarp",
                                   "time_scalar": sp, "metadata": {}}] if sp != 1 else [],
                      "media_reference": {"OTIO_SCHEMA": "ExternalReference.1", "target_url": Path(c["src"]).as_uri(),
                                          "available_range": None, "metadata": {}}})
    total = starts[-1] + durs[-1]
    marks = [{"OTIO_SCHEMA": "Marker.2", "name": f"{m['type']}: {m['label']}"[:80], "marked_range": rng(t, 0),
              "color": OTIO_COLORS.get(m["type"], "ORANGE"), "comment": m.get("source", ""), "metadata": {}}
             for t, m in tl_marks]
    tracks = [{"OTIO_SCHEMA": "Track.1", "name": "V1", "kind": "Video", "children": items, "source_range": None,
               "effects": [], "markers": marks, "metadata": {}}]
    for name, f in audio_files:
        tracks.append({"OTIO_SCHEMA": "Track.1", "name": name, "kind": "Audio", "source_range": None, "effects": [],
                       "markers": [], "metadata": {},
                       "children": [{"OTIO_SCHEMA": "Clip.1", "name": name, "source_range": rng(0, total), "effects": [],
                                     "markers": [], "metadata": {},
                                     "media_reference": {"OTIO_SCHEMA": "ExternalReference.1",
                                                         "target_url": Path(f).as_uri(), "available_range": None,
                                                         "metadata": {}}}]})
    doc = {"OTIO_SCHEMA": "Timeline.1", "name": Path(path).stem, "metadata": {}, "global_start_time": None,
           "tracks": {"OTIO_SCHEMA": "Stack.1", "name": "tracks", "children": tracks, "source_range": None,
                      "effects": [], "markers": [], "metadata": {}}}
    Path(path).write_text(json.dumps(doc, indent=1), encoding="utf-8")


def voice_of(plan, s):
    return tts.voice_settings(deep_merge(s["profile"].get("voice", {}), plan.get("voice") or {}))


def prepare(plan_path, fmt=None, log=print):
    """Everything decided before any media is made: settings, final clip list, music choice and timing."""
    plan = load_plan(plan_path)
    if fmt:
        plan["format"] = fmt
    s = settings_for(plan)
    errors, warnings = validate(plan, s)
    if errors:
        raise CFError("edit plan is invalid:\n  - " + "\n  - ".join(errors))
    clips = [dict(c) for c in plan["clips"]]
    src, marks = analysis_markers(plan)
    if s.get("punch_kills"):
        auto_punch(clips, src, marks)
    track, mood = music_choice(plan, s)
    mopt = plan["music"] if isinstance(plan.get("music"), dict) else {}
    mstart = mopt.get("start", 0.0)
    if track and "drop_at" in mopt:
        mstart, w = music.start_for(music.cues(track), mopt["drop_at"])
        if w:
            warnings.append(w)
    # where the drop really plays (it can land early when the track's drop comes before drop_at)
    drop_out = music.drop_time(music.cues(track), mstart) if track and "drop_at" in mopt else None
    if s.get("beat_sync") and track:
        beat_sync(clips, [b - mstart for b in music.cues(track)["beats"] if b >= mstart], s)
        log(f"beat sync: cuts snapped to the beat of {Path(track).name}")
    end_card = plan.get("end_card", s.get("end_card"))
    if end_card:
        ec = s["profile"].get("end_card", {})
        if ec.get("lines"):
            clips.append({"card": {"text": ec["lines"][0], "sub": "\n".join(ec["lines"][1:])},
                          "duration": ec.get("duration", 3), "transition": {"type": "fade", "duration": 0.5}})
    return {"plan": plan, "s": s, "clips": clips, "src": src, "marks": marks, "track": track, "mood": mood,
            "mopt": mopt, "mstart": mstart, "drop_out": drop_out, "warnings": warnings}


def media(prep, starts, total, work, log=print):
    """Narration, music bed, captions, overlays and SFX for a timeline (shared by render and the FilmCraft build)."""
    plan, s, clips, src, marks = (prep[k] for k in ("plan", "s", "clips", "src", "marks"))
    track, mood, mopt, mstart, drop_out = (prep[k] for k in ("track", "mood", "mopt", "mstart", "drop_out"))
    lines = place(plan.get("narration") or [], starts, total)
    narr, narr_lines = build_narration(lines, total, work, voice_of(plan, s), log)
    bed = None
    if track:
        music.make_bed(work / "music.wav", total, track=track, duck=narr, start=mstart,
                       volume=mopt.get("volume", s["music_volume"]))
        bed = work / "music.wav"
        log(f"music: {Path(track).name} from {mstart:.1f}s" + (f", drop at {drop_out:.1f}s" if drop_out else ""))
    elif mood:
        log(f"warning: no tracks in music/{mood}/ - rendering without music")
    cap = caption_mode(plan)
    caps = (transcript_captions(plan, clips, starts, s) if cap == "transcript" else
            narration_captions(narr_lines, s) if cap == "narration" else
            srt_captions(abspath(plan, cap)) if cap != "none" else [])
    subs = place(caps, starts, total)
    ac = plan.get("auto_callouts", s.get("auto_callouts", False))
    if ac:
        caps = caps + auto_callouts(clips, starts, src, marks, s, ac if isinstance(ac, list) else ["kill", "death", "achievement"])
    texts = place(plan.get("overlays") or [], starts, total, default_len=2.5) + place(caps, starts, total)
    fx = sfx_events(plan, s, clips, starts, total, texts, drop_out)
    fx_wav = build_sfx(fx, total, work)
    if fx:
        log(f"sfx: {len(fx)} effects ({', '.join(sorted(set(e['role'] for e in fx)))})")
    return {"narr": narr, "narr_lines": narr_lines, "bed": bed, "caps": caps, "subs": subs, "texts": texts,
            "fx": fx, "fx_wav": fx_wav}


def render(plan_path, preview=False, validate_only=False, voice=False, fmt=None, log=print, thumbnail_only=False):
    p = prepare(plan_path, fmt, log)
    plan, s, clips, src, marks, track, warnings = (p[k] for k in ("plan", "s", "clips", "src", "marks", "track", "warnings"))
    est = [clip_len(c) for c in clips]
    if validate_only:
        starts, total = timeline(clips, est, s)
        log(summary(plan, s, clips, est, starts, total, warnings))
        if voice and plan.get("narration"):  # speak the script now so its timing is real, not guessed
            for ln in voice_lines(place(plan["narration"], starts, total), total, voice_of(plan, s), log):
                log(f"  voice {ln['start']:6.2f}-{ln['start'] + ln['dur']:6.2f}s  \"{ln['text'][:60]}\"")
        return None

    scale = 0.4 if preview else 1
    if thumbnail_only:  # redo <name>.jpg from the existing render (estimated timeline), no video work
        out = abspath(plan, Path(plan["output"]) if plan.get("output") else default_output(plan, plan["preset"]))
        out = out.with_name(out.stem + "_preview.mp4") if preview else latest(out)
        if not out.is_file():
            raise CFError(f"--thumbnail-only needs an existing render: {out}")
        starts, total = timeline(clips, est, s)
        work = out.parent / ".clipforge_work" / out.stem.removesuffix("_preview")
        work.mkdir(parents=True, exist_ok=True)
        thumbnail(out, plan, s, clips, starts, est, total, [clip_markers(c, src, marks) for c in clips], work, [], log,
                  bake_ok=False)
        return out.with_suffix(".jpg")
    W, H = (int(s["width"] * scale) // 2 * 2, int(s["height"] * scale) // 2 * 2)
    fps = s["fps"]
    out = Path(plan["output"]) if plan.get("output") else default_output(plan, plan["preset"])
    out = abspath(plan, out)
    if preview:
        out = out.with_name(out.stem + "_preview.mp4")
    else:
        out = unique(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    work = out.parent / ".clipforge_work" / out.stem.removesuffix("_preview")
    work.mkdir(parents=True, exist_ok=True)

    log(f"rendering {len(clips)} segments at {W}x{H}...")
    segs = [render_segment(c, i, s, W, H, fps, work, preview) for i, c in enumerate(clips)]
    durs = [probe(p)["duration"] for p in segs]
    starts, total = timeline(clips, durs, s)
    log(summary(plan, s, clips, durs, starts, total, warnings))

    m = media(p, starts, total, work, log)
    narr, bed, subs, texts, fx_wav = (m[k] for k in ("narr", "bed", "subs", "texts", "fx_wav"))
    vchain = [text_filter(o, s, W, H, work, n) for n, o in enumerate(texts)]

    # join + final mix in one encode
    inputs, g = [], []
    for i, p in enumerate(segs):
        inputs += ["-i", p.name]
        g.append(f"[{i}:v]settb=AVTB[s{i}]")  # concat emits 1/1000000; xfade needs both inputs on the same timebase
    v, a, acc = "[s0]", "[0:a]", durs[0]
    for i in range(1, len(segs)):
        t = transition_of(clips[i], s)
        if t["type"] == "cut":
            g.append(f"{v}{a}[s{i}][{i}:a]concat=n=2:v=1:a=1[v{i}][a{i}]")
        else:
            g.append(f"{v}[s{i}]xfade=transition={t['type']}:duration={t['duration']}:offset={acc - t['duration']:.3f}[v{i}]")
            g.append(f"{a}[{i}:a]acrossfade=d={t['duration']}[a{i}]")
        v, a = f"[v{i}]", f"[a{i}]"
        acc += durs[i] - t["duration"]
    if vchain:
        g.append(f"{v}{','.join(vchain)}[vt]")
        v = "[vt]"
    logo = s["profile"].get("logo")
    if logo and plan.get("logo", True):
        if Path(logo).is_file():
            k = len(segs)
            inputs += ["-i", logo]
            p = s["profile"]
            mx, my = round(W * 0.03), round(W * 0.03)
            pos = {"top-right": f"W-w-{mx}:{my}", "top-left": f"{mx}:{my}",
                   "bottom-right": f"W-w-{mx}:H-h-{my}", "bottom-left": f"{mx}:H-h-{my}"}[p.get("logo_position", "top-right")]
            g.append(f"[{k}:v]scale={round(W * p.get('logo_scale', 0.12))}:-1,format=rgba,"
                     f"colorchannelmixer=aa={p.get('logo_opacity', 0.85)}[lg];{v}[lg]overlay={pos}[vl]")
            v = "[vl]"
        else:
            log(f"warning: logo not found, skipped: {logo}")
    g.append(f"{a}volume={s['source_volume']}[src]")
    mix = ["[src]"]
    if narr:
        k = len(inputs) // 2
        inputs += ["-i", narr.name]
        g.append(f"[{k}:a]volume={s['narration_volume']},asplit=3[n1][n2][n3];[src][n1]sidechaincompress=threshold=0.03:"
                 f"ratio=4:attack=15:release=400[srcd]")
        mix = ["[srcd]", "[n2]"]
    if bed:
        k = len(inputs) // 2
        inputs += ["-i", bed.name]
        mix.append(f"[{k}:a]")
    if fx_wav:  # effects duck under narration like the game audio
        k = len(inputs) // 2
        inputs += ["-i", fx_wav.name]
        g.append(f"[{k}:a][n3]sidechaincompress=threshold=0.03:ratio=4:attack=15:release=400[fxd]" if narr
                 else f"[{k}:a]anull[fxd]")
        mix.append("[fxd]")
    elif narr:
        g.append("[n3]anullsink")
    g.append(f"{''.join(mix)}amix=inputs={len(mix)}:normalize=0:duration=first,alimiter=limit=0.95[aout]")
    enc = venc(s, 30, "ultrafast") if preview else venc(s, s.get("crf", 20), "medium")
    run(["ffmpeg", *inputs, "-filter_complex", ";".join(g), "-map", v, "-map", "[aout]", "-t", f"{total:.3f}",
         *enc, "-pix_fmt", "yuv420p", "-r", str(fps), "-c:a", "aac", "-b:a", "192k",
         "-movflags", "+faststart", str(out)], cwd=work)
    for p in segs:  # rebuilt on every render; at -crf 14 they are bigger than the output
        p.unlink()
    if not preview:
        audio = [(n, f) for n, f in (("Narration", narr), ("Music", bed), ("SFX", fx_wav)) if f]
        tl_marks = [(t0 + t, m) for c, t0 in zip(clips, starts) for t, m in clip_markers(c, src, marks)]
        write_otio(out.with_suffix(".otio"), clips, durs, starts, fps, s, audio, tl_marks)
    marks_by_clip = [clip_markers(c, src, marks) for c in clips]
    if plan.get("thumbnail", {}) is not False:
        thumbnail(out, plan, s, clips, starts, durs, total, marks_by_clip, work, enc, log, bake_ok=not preview)
    if subs:
        write_srt(subs, out.with_suffix(".srt"))
    share = write_share(out, plan, chapters(clips, starts, total, marks_by_clip, plan.get("story")),
                        music.credit(track) if track else None)
    log(f"done: {out}  ({probe(out)['duration']:.1f}s)\nshare: {share}")
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("plan")
    ap.add_argument("--preview", action="store_true", help="fast 40%%-size render")
    ap.add_argument("--validate", action="store_true", help="check the plan and print the summary only")
    ap.add_argument("--format", choices=sorted(FORMATS), help="export size, overrides the plan: youtube/1080p, 2k/1440p, 4k, shorts/reels/tiktok/vertical")
    ap.add_argument("--voice", action="store_true", help="with --validate: speak the narration and print each line's real timing")
    ap.add_argument("--thumbnail-only", action="store_true", help="only redo <name>.jpg from the existing render")
    a = ap.parse_args()
    render(a.plan, a.preview, a.validate, a.voice, a.format, thumbnail_only=a.thumbnail_only)


if __name__ == "__main__":
    main_guard(main)
