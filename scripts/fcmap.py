"""ClipForge edit (render.prepare + render.media) -> FilmCraft command steps for filmcraft.run_steps.

Pure apart from probing the sources' frame sizes. Steps reference earlier results as {"$": "name.path"}.
"""
import math
import struct
from pathlib import Path

import render
from cf import find_font, probe

TICKS = 254016000000  # FilmCraft timeline ticks per second

# lumetri values standing in for render.GRADES' ffmpeg filters (saturation 100 = unchanged)
GRADE_LUMETRI = {
    "none": {},
    "vivid": {"contrast": 8, "saturation": 135},
    "warm": {"temperature": 15, "saturation": 110},
    "cool": {"temperature": -12, "saturation": 105},
    "cinematic": {"contrast": 12, "saturation": 90, "shadow_tint": "#2a4a66", "highlight_tint": "#806040"},
    "bw": {"saturation": 0, "contrast": 10},
}
TRANSITIONS = {  # ClipForge xfade name -> FilmCraft video transition id
    "fade": "cross_dissolve", "dissolve": "cross_dissolve", "fadeblack": "dip_to_black", "fadewhite": "dip_to_white",
    "wipeleft": "linear_wipe", "wiperight": "linear_wipe", "wipeup": "linear_wipe", "wipedown": "linear_wipe",
    "slideleft": "slide", "slideright": "slide", "slideup": "slide", "slidedown": "slide",
    "smoothleft": "push", "smoothright": "push", "circleopen": "iris_round", "circleclose": "iris_round",
    "radial": "clock_wipe", "pixelize": "mosaic_transition", "zoomin": "cross_zoom", "hblur": "blur_dissolve",
    "distance": "cross_dissolve",
}
MARKER_COLORS = {"kill": "#e5484d", "death": "#8e4ec6", "achievement": "#ffc53d", "manual": "#30a46c",
                 "highlight": "#05a2c2", "chat": "#0090ff", "custom": "#f76b15"}


def ticks(sec):
    return round(sec * TICKS)


def db(volume):
    return round(20 * math.log10(volume), 2) if volume > 0 else -96.0


def font_face(path):
    """(family, style) from a TrueType/OpenType file's name table (IDs 1 and 2)."""
    data = Path(path).read_bytes()
    tables = struct.unpack(">H", data[4:6])[0]
    off = next(struct.unpack(">I", data[12 + 16 * i + 8:12 + 16 * i + 12])[0] for i in range(tables)
               if data[12 + 16 * i:12 + 16 * i + 4] == b"name")
    count, strings = struct.unpack(">HH", data[off + 2:off + 6])
    names = {}
    for i in range(count):
        plat, _, _, nid, length, at = struct.unpack(">HHHHHH", data[off + 6 + 12 * i:off + 18 + 12 * i])
        raw = data[off + strings + at:off + strings + at + length]
        if nid in (1, 2) and (plat == 3 or nid not in names):
            names[nid] = raw.decode("utf-16-be" if plat == 3 else "latin-1", "replace")
    return names.get(1, ""), names.get(2, "Regular")


def font_for(s, role, fonts, unmapped):
    """FilmCraft font family + style for a profile font role; Arial when FilmCraft can't see the profile's font."""
    family, style = font_face(find_font(s["profile"].get("fonts", {}).get(role) or role))
    if family in fonts:
        return family, style
    fb = ("Arial", "Bold") if role == "title" else ("Arial", "Regular")
    note = f"{role} font {family} not installed: used {' '.join(fb) if fb[1] != 'Regular' else fb[0]}"
    if note not in unmapped:
        unmapped.append(note)
    return fb


def lanes(spans, first):
    """A track number per (start, end) span so spans on one track never overlap."""
    ends, out = [], []
    for a, b in spans:
        k = next((k for k, e in enumerate(ends) if e <= a), None)
        if k is None:
            ends.append(b)
            k = len(ends) - 1
        ends[k] = b
        out.append(first + k)
    return out


def commands(prep, m, starts, total, fonts):
    """(steps, unmapped): the whole edit as FilmCraft commands, and what couldn't be carried over."""
    plan, s, clips = prep["plan"], prep["s"], prep["clips"]
    W, H, fps = s["width"], s["height"], s["fps"]
    steps, unmapped = [{"id": "file.newProject", "params": {"name": plan.get("title") or "ClipForge"}}], []
    srcs = sorted({c["src"] for c in clips if "card" not in c})
    for k, src in enumerate(srcs):
        steps.append({"id": "file.import", "params": {"paths": [src]}, "as": f"src{k}"})
    steps.append({"id": "file.newSequence", "params": {"name": plan.get("title") or "edit", "width": W, "height": H,
                                                         "fps": fps}, "as": "seq"})
    sizes = {src: probe(src) for src in srcs}
    ends = starts[1:] + [total]
    for i, (c, t0, t1) in enumerate(zip(clips, starts, ends)):
        dur = t1 - t0  # timeline length up to the next clip (transitions overlap, as in ClipForge)
        if "card" in c:
            bg = c["card"].get("bg") or s["profile"].get("colors", {}).get("card_bg", "#000000")
            steps += [{"id": "file.newColorMatte", "params": {"color": bg, "seconds": dur}, "as": f"card{i}"},
                      {"id": "timeline.place", "params": {"item": {"$": f"card{i}.item"}, "track": "V1", "seconds": t0,
                                                          "insert": False, "duration": {"seconds": dur}}, "as": f"v{i}"}]
        else:
            steps += clip_steps(c, i, t0, dur, s, W, H, sizes[c["src"]], f"src{srcs.index(c['src'])}", unmapped)
        t = render.transition_of(c, s)
        if i and t["type"] != "cut":
            steps.append({"id": "sequence.applyVideoTransition",
                          "params": {"clip": {"$": f"v{i}.clips.0"}, "effect": TRANSITIONS.get(t["type"], "cross_dissolve"),
                                     "frames": max(1, round(t["duration"] * fps)), "edge": "in"}})
    for c, t0 in zip(clips, starts):
        for t, mk in render.clip_markers(c, prep["src"], prep["marks"]):
            steps.append({"id": "markers.add", "params": {"target": "program", "time": ticks(t0 + t),
                                                          "name": f"{mk['type']}: {mk.get('label', '')}"[:80],
                                                          "color": MARKER_COLORS.get(mk["type"], "#f76b15")}})
    steps += text_steps(prep, m, starts, total, fonts, unmapped)
    steps += audio_steps(prep, m, starts, total)
    video = max([2] + [st["params"]["track"] + 1 for st in steps if st["id"] == "graphics.newText"])
    audio = max([2] + [int(st["params"]["track"][1:]) for st in steps
                       if st["id"] == "timeline.place" and str(st["params"].get("track", "")).startswith("A")])
    logo = logo_steps(prep, total, video)
    seq = next(st for st in steps if st["id"] == "file.newSequence")
    seq["params"].update(video=video + (1 if logo else 0), audio=audio)
    return steps + logo, unmapped


def text_steps(prep, m, starts, total, fonts, unmapped):
    """Overlays, callouts and card text as graphics on V3+; captions on caption track C1."""
    s, W, H = prep["s"], prep["s"]["width"], prep["s"]["height"]
    subs = m["subs"]
    items = [o for o in m["texts"] if o not in subs]
    for c, t0, t1 in zip(prep["clips"], starts, starts[1:] + [total]):
        if "card" in c:
            items.append({"text": c["card"]["text"], "style": "title", "position": "center", "start": t0, "end": t1,
                          **({"_y": H * 0.40, "_up": True} if c["card"].get("sub") else {})})
            if c["card"].get("sub"):
                items.append({"text": c["card"]["sub"], "style": "caption", "start": t0, "end": t1, "_y": H * 0.46})
    out = []
    for n, (o, track) in enumerate(zip(items, lanes([(o["start"], o["end"]) for o in items], 2))):
        st = render.STYLES[o.get("style", "caption")]
        px, lines, _ = render.text_layout(o, s, W, H)
        th = px * 1.15 * len(lines)
        xe, ye = render.POSITIONS[render.pos_name(o, W, H)]
        env = {"w": W, "h": H, "text_w": 0, "text_h": th}
        y = o["_y"] - (th if o.get("_up") else 0) if "_y" in o else eval(ye, {}, env)  # POSITIONS are our own constants
        centred = "text_w" in xe
        family, style = font_for(s, o.get("font") or st["font"], fonts, unmapped)
        colors = s["profile"].get("colors", {})
        props = {"fill_color": colors.get("text", "#FFFFFF"), "align": "center" if centred else "left",
                 "stroke": True, "stroke_width": max(1, round(s["profile"].get("caption_style", {}).get("outline", 3) * px / 60)),
                 "font": family, "font_style": style}
        if st.get("box"):
            props.update(stroke=False, background=True, background_color=colors.get(st["box"], "#000000"))
        out += [{"id": "graphics.newText", "params": {"text": "\n".join(lines), "size": px, "track": track,
                                                      "position": [round(W / 2 if centred else eval(xe, {}, env)), round(y + px * 0.8)],
                                                      "time": ticks(o["start"]), "seconds": round(o["end"] - o["start"], 3)},
                 "as": f"t{n}"},
                {"id": "graphics.set", "params": {"clip": {"$": f"t{n}.clip"}, "layer": 0, "props": props}}]
    if subs:
        px, _, acc = render.text_layout(subs[0], s, W, H)
        xe, ye = render.POSITIONS[render.pos_name(subs[0], W, H)]
        family, style = font_for(s, "body", fonts, unmapped)
        colors = s["profile"].get("colors", {})
        style_p = {"track": {"$": "cap.track"}, "font": family, "fontStyle": style, "size": px, "anchor": "bottom",
                   "align": "center", "margin": round(max(0.02, 1 - eval(ye, {}, {"w": W, "h": H, "text_h": px * 1.15}) / H - px * 1.15 / H), 3),
                   "color": "#FFFF00" if acc else colors.get("text", "#FFFFFF"),
                   "outline": 0 if acc else s["profile"].get("caption_style", {}).get("outline", 3),
                   "outlineColor": colors.get("outline", "#000000"), "background": False}
        if acc:
            style_p.update(background=True, backgroundColor="#000000ff")
        out += [{"id": "captions.newTrack", "params": {"format": "Subtitle", "name": "Captions"}, "as": "cap"},
                {"id": "captions.setStyle", "params": style_p}]
        fps = s["fps"]
        for c in subs:  # whole frames: abutting cues would otherwise overlap after FilmCraft snaps them
            a, b = round(c["start"] * fps), round(c["end"] * fps)
            if b > a:
                out.append({"id": "captions.add", "params": {"track": {"$": "cap.track"}, "seconds": a / fps,
                                                             "durationSeconds": (b - a) / fps,
                                                             "text": "\n".join(render.text_layout(c, s, W, H)[1])}})
    return out


def audio_steps(prep, m, starts, total):
    """Game audio level + ducking, narration lines (A2), music bed (A3) and SFX (A4+), each a separate clip."""
    s, clips = prep["s"], prep["clips"]
    out, narr = [], m["narr_lines"]
    for i, (c, t0, t1) in enumerate(zip(clips, starts, starts[1:] + [total])):
        if "card" in c or not c.get("_has_audio"):
            continue
        level = -96.0 if c.get("mute") else db(s["source_volume"])
        clip = {"$": f"v{i}.clips.1"}
        if level:
            out.append({"id": "clipMixer.set", "params": {"clip": clip, "effect": "volume", "param": "level", "value": level}})
        for ln in narr:  # duck the game under each narration line, like render's sidechain compressor
            a, b = ln["start"], ln["start"] + ln["dur"]
            if a < t1 and b > t0:
                for at, v in ((a - 0.1, level), (a, level - 10), (b, level - 10), (b + 0.3, level)):
                    out.append({"id": "clipMixer.set", "params": {"clip": clip, "effect": "volume", "param": "level",
                                                                  "value": v, "keyframe": True, "time": ticks(max(0.0, at))}})
    imports = {}

    def place(path, at, track, volume, name):
        if str(path) not in imports:
            imports[str(path)] = f"a{len(imports)}"
            out.append({"id": "file.import", "params": {"paths": [str(path)]}, "as": imports[str(path)]})
        out.append({"id": "timeline.place", "params": {"item": {"$": f"{imports[str(path)]}.items.0"}, "track": track,
                                                       "seconds": round(at, 3), "insert": False, "video": False}, "as": name})
        if volume != 1:
            out.append({"id": "clipMixer.set", "params": {"clip": {"$": f"{name}.clips.0"}, "effect": "volume",
                                                          "param": "level", "value": db(volume)}})

    for j, ln in enumerate(narr):
        place(ln["wav"], ln["start"], "A2", s["narration_volume"], f"n{j}")
    if m["bed"]:
        place(m["bed"], 0, "A3", 1, "bed")  # the bed is already trimmed, levelled and ducked
    fx = m["fx"]
    lens = [probe(e["file"])["duration"] for e in fx]
    for j, (e, track) in enumerate(zip(fx, lanes([(e["t"], e["t"] + n) for e, n in zip(fx, lens)], 4))):
        place(e["file"], e["t"], f"A{track}", e["volume"], f"fx{j}")
    return out


def logo_steps(prep, total, track):
    """The profile logo on its own top video track for the whole edit."""
    plan, s = prep["plan"], prep["s"]
    p, W = s["profile"], s["width"]
    logo = p.get("logo")
    if not (logo and plan.get("logo", True) and Path(logo).is_file()):
        return []
    info = probe(logo)
    lw = W * p.get("logo_scale", 0.12)
    lh = lw * info["height"] / info["width"]
    mx = W * 0.03
    x = {"right": W - mx - lw / 2, "left": mx + lw / 2}[p.get("logo_position", "top-right").split("-")[1]]
    y = mx + lh / 2 if p.get("logo_position", "top-right").startswith("top") else s["height"] - mx - lh / 2
    clip = {"$": "logo_v.clips.0"}
    return [{"id": "file.import", "params": {"paths": [str(Path(logo).resolve())]}, "as": "logo"},
            {"id": "timeline.place", "params": {"item": {"$": "logo.items.0"}, "track": f"V{track + 1}", "seconds": 0,
                                                "insert": False, "duration": {"seconds": total}, "audio": False}, "as": "logo_v"},
            {"id": "effects.setParam", "params": {"clip": clip, "effect": "motion", "param": "scale",
                                                  "value": round(lw / info["width"] * 100, 2)}},
            {"id": "effects.setParam", "params": {"clip": clip, "effect": "motion", "param": "position", "value": [round(x), round(y)]}},
            {"id": "effects.setParam", "params": {"clip": clip, "effect": "opacity", "param": "opacity",
                                                  "value": round(p.get("logo_opacity", 0.85) * 100)}}]


def clip_steps(c, i, t0, dur, s, W, H, info, src_name, unmapped):
    speed = c.get("speed", 1)
    fit = c.get("fit", s["fit"])
    w, h = info["width"], info["height"]
    fill, fitted = max(W / w, H / h) * 100, min(W / w, H / h) * 100
    place = {"item": {"$": f"{src_name}.items.0"}, "seconds": t0, "insert": False,
             "sourceIn": {"seconds": c["in"]}, "duration": {"seconds": dur * speed}}
    out = []
    if fit == "blur":  # blurred fill copy under the fitted frame, like render_segment
        out += [{"id": "timeline.place", "params": {**place, "track": "V1", "audio": False}, "as": f"bg{i}"},
                {"id": "effects.setParam", "params": {"clip": {"$": f"bg{i}.clips.0"}, "effect": "motion",
                                                      "param": "scale", "value": round(fill, 2)}},
                {"id": "effects.apply", "params": {"clips": [{"$": f"bg{i}.clips.0"}], "effect": "gaussian_blur"},
                 "as": f"bl{i}"},
                {"id": "effects.setParam", "params": {"clip": {"$": f"bg{i}.clips.0"}, "effect": {"$": f"bl{i}.applied.0.index"},
                                                      "param": "blurriness", "value": 60}}]
        if speed != 1:
            out.append({"id": "clip.speedDuration", "params": {"clips": [{"$": f"bg{i}.clips.0"}], "speed": speed * 100,
                                                               "ripple": False}})
        base, track = fitted, "V2"
    else:
        base, track = (fill if fit == "crop" else fitted), "V1"
    out.append({"id": "timeline.place", "params": {**place, "track": track}, "as": f"v{i}"})
    clip = {"$": f"v{i}.clips.0"}
    if speed != 1:
        out.append({"id": "clip.speedDuration", "params": {"clips": [clip], "speed": speed * 100, "ripple": False}})
    z = c.get("zoom", s.get("zoom", 1))
    z0, z1 = (z if isinstance(z, list) else [z, z])
    out.append({"id": "effects.setParam", "params": {"clip": clip, "effect": "motion", "param": "scale",
                                                     "value": round(base * z0, 2)}})
    if z0 != z1:  # ramp across the clip
        for at, zz in ((t0, z0), (t0 + dur, z1)):
            out.append({"id": "effects.setParam", "params": {"clip": clip, "effect": "motion", "param": "scale",
                                                             "value": round(base * zz, 2), "time": ticks(at), "keyframe": True}})
    if c.get("punch"):  # instant zoom-in at `at`: hold the base until one frame before
        at, pz = t0 + c["punch"]["at"], c["punch"].get("zoom", 1.25)
        for when, zz in ((at - 1 / s["fps"], z0), (at, z0 * pz)):
            out.append({"id": "effects.setParam", "params": {"clip": clip, "effect": "motion", "param": "scale",
                                                             "value": round(base * zz, 2), "time": ticks(when), "keyframe": True}})
    grade = GRADE_LUMETRI.get(c.get("color", s.get("color", "none")), {})
    if grade:
        out.append({"id": "effects.apply", "params": {"clips": [clip], "effect": "lumetri"}, "as": f"g{i}"})
        out += [{"id": "effects.setParam", "params": {"clip": clip, "effect": {"$": f"g{i}.applied.0.index"},
                                                      "param": k, "value": v}} for k, v in grade.items()]
    for key in ("crop", "shake"):
        if c.get(key):
            unmapped.append(f"clip {i + 1} {key}")
    return out
