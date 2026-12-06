"""ClipForge edit (render.prepare + render.media) -> FilmCraft command steps for filmcraft.run_steps.

Pure apart from probing the sources' frame sizes. Steps reference earlier results as {"$": "name.path"}.
"""
from pathlib import Path

import render
from cf import probe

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
    return steps, unmapped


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
