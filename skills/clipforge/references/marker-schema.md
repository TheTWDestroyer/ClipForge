# Markers

Every marker source produces the same shape, with times relative to the start of the recording being analyzed:

```json
{ "time_s": 312.4, "type": "kill", "label": "killed Steve", "source": "minecraft_log:latest.log",
  "confidence": 0.95, "priority": 2, "end_s": 330.0, "sources": ["minecraft_log:latest.log", "vision_detect"] }
```

| field | meaning |
|---|---|
| `time_s` | seconds from the recording start |
| `type` | `kill`, `death`, `achievement`, `manual`, `highlight`, `chat`, `custom` |
| `label` | human text (death message, advancement name, your tag) |
| `source` | module that produced it |
| `confidence` | 0-1. Logs/timelines ~0.9-1, saved clips 0.6-0.8, vision ≤ 0.5 |
| `priority` | 1 (filler) - 3 (must include). Manual markers are 3 |
| `end_s` | only for ranges (a saved NVIDIA/Steam clip = `highlight` covering it) |
| `sources` | after merging: every source that reported it |

**Merging:** point markers of the same type within 3 s are one event. The higher-confidence report wins, and its
priority becomes the highest of the group. Ranges are never merged.

## Sources (`scripts/markers/`)

| module | what | alignment |
|---|---|---|
| `minecraft_log` | deaths (all vanilla messages), PvP kills (death messages naming you as killer), advancements/challenges/goals, chat (`include_chat`), profile `log_regex` | log wall-clock time (local) + file date, midnight rollover handled; vanilla, CurseForge, Prism, Modrinth via `config.json` `log_dirs` |
| `hotkey_log` | your hotkey presses (F9 marker, F10 marker + typed tag) from `~/.clipforge/markers.jsonl`. The OBS highlights script writes here too: `obs_live:minecraft` and `obs_live:hotkey` sources arrive via `hotkey_log` | epoch timestamps |
| `obs_chapters` | OBS chapter markers (Hybrid MP4/MOV + "Add Chapter Marker" hotkey) | in the file itself |
| `steam_timeline` | Steam Timeline `usermarker` (Ctrl+F12) -> manual; game events (kills, deaths, objectives in Timeline games) mapped by keywords | `daterecorded` + entry ms |
| `overlap` | NVIDIA / Steam clips saved during this recording -> `highlight` ranges (+ their event, e.g. NVIDIA "Death") | wall-clock overlap |
| `vision_detect` | profile `vision_cues` (fallback for any game; opt-in) | sampled frames |

`markers.jsonl` lines: `{"t": epoch, "type", "label", "source", "confidence", "priority", "game"}`. Only `t` is
required. Defaults: `type` manual, `confidence` 1.0, `priority` 3 if manual else 2, `source` `hotkey_log`. An unknown
`type` becomes `custom`. Old `{"t", "type", "label"}` lines still work.

Start times: OBS from the filename (or creation time), NVIDIA from the filename, Steam from the DASH manifest and
clip.pb, any other file from modified time minus duration. Every alignment depends on the clock of the PC that
recorded.

## Vision cues

```json
"vision_cues": [
  { "kind": "tint", "type": "death", "label": "death screen", "color": [110, 25, 25], "tolerance": 80, "min_fraction": 0.6 },
  { "kind": "template", "type": "death", "template": "assets/you_died.png", "ref_width": 1920, "threshold": 0.75,
    "region": [0.25, 0.3, 0.5, 0.3] },
  { "kind": "change", "type": "kill", "region": [0.75, 0.0, 0.25, 0.25], "threshold": 25 }
]
```
- `tint`: share of pixels within `tolerance` (RGB distance) of `color` is ≥ `min_fraction`.
- `template`: OpenCV match of a PNG cut from a `ref_width`-wide screenshot (e.g. a "YOU DIED" banner) ≥ `threshold`.
- `change`: mean pixel change in `region` between samples ≥ `threshold` (kill feed). Noisy: tune it on real footage.
- `region` = `[x, y, w, h]` as fractions of the frame; `cooldown` s between hits (default 6); `confidence` cap (default 0.5).
The Minecraft red-tint cue was tuned on synthetic frames only. Check it against a real death before relying on it.
