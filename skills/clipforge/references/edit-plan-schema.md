# Edit plan schema (`*.plan.json`)

`render.py` validates every field and lists all errors at once (`--validate` checks without rendering).
Relative paths resolve against the plan file's folder. Times are seconds.

```json
{
  "source": "F:/Recording stuff/2026-12-01 21-00-00.mkv",
  "preset": "short-highlight",
  "profile": "minecraft",
  "brand": "EtherealMC",
  "title": "castle clutch",
  "analysis": "2026-12-01 21-00-00.analysis/analysis.json",
  "settings": { "color": "vivid" },
  "clips": [
    { "in": 312.0, "out": 318.5, "zoom": [1.0, 1.2] },
    { "in": 640.2, "out": 646.0, "speed": 0.5, "transition": "fade" },
    { "card": { "text": "DAY 2", "sub": "the nether" }, "duration": 2 }
  ],
  "overlays": [
    { "text": "1 heart left...", "style": "hook", "start": 0, "end": 2 },
    { "text": "CLUTCH!", "style": "callout", "clip": 1, "at": 0.8, "dur": 1.5 }
  ],
  "narration": [ { "text": "Welcome back to Ethereal.", "start": 0.3 } ],
  "music": { "mood": "hype" },
  "captions": "narration",
  "story": { "angle": "one-heart castle clutch", "hook": "1 heart left...", "moments": ["the clutch", "the nether"], "outro": "Join EtherealMC" },
  "share": { "titles": ["1 HEART CLUTCH", "Castle clutch", "I almost lost it all"], "description": "Day 2 siege on the castle.", "hashtags": ["#minecraft", "#clutch", "#shorts"], "post": "1 heart left. Castle clutch." }
}
```

## Top level

| field | type | default | meaning |
|---|---|---|---|
| `source` | path | required unless every clip has `src` | default source video for clips |
| `preset` | string | required | `short-highlight`, `showcase`, `trailer`, `tutorial`, `montage` (presets.md) |
| `profile` | name or .json path | `default` | branding and marker rules (profile-schema.md) |
| `brand` | string | none | sub-brand inside the profile (e.g. `EtherealMC`) |
| `format` | string | preset size | export size: `youtube`/`1080p` 1920x1080, `2k`/`1440p` 2560x1440, `4k`/`2160p` 3840x2160, `shorts`/`reels`/`tiktok`/`vertical` 1080x1920. Flipping orientation switches `fit` to `blur`. `render.py --format X` overrides it per render |
| `title` | string | source file name | used in the output file name |
| `output` | path | `<source dir>/output/<title>_<preset>[_<brand>][_<format>].mp4` | final file. A final render never overwrites: it adds `_2`, `_3`... Previews always overwrite `<name>_preview.mp4` |
| `analysis` | path | none | analysis.json from analyze.py. Needed for auto callouts, kill punch-ins, `captions: "transcript"`, OTIO markers |
| `tone` | string | none (Claude sets it, from config `defaults.tone` when the request implies none) | `hype`, `chill`, `funny`, `cinematic`, `deadpan`, `caster` (tones.md). Sets pacing, text case/size, transitions, grade, SFX and music mood; `settings` override it |
| `settings` | object | `{}` | overrides any preset key (see presets.md), e.g. `{"fit": "crop", "color": "none", "music_volume": 0.2}` |
| `clips` | list | required | the edit, in order (below) |
| `overlays` | list | `[]` | text on the output timeline (below) |
| `narration` | list | `[]` | TTS lines (below) |
| `voice` | object | profile `voice` | `{engine: piper\|edge, piper_voice, edge_voice, speed 0.5-2}` |
| `music` | `false` / mood / object | profile mood for the preset | `"hype"`, `{"mood": "epic", "volume": 0.4}`, or `{"track": "D:/music/song.mp3"}`. `false` = none. Ducks under narration automatically |
| `music.start` | number | 0 | seconds into the track to start; the track loops from its top afterwards |
| `music.drop_at` | number | none | output time (s) where the track's first drop should land; renderer sets `start = drops[0] - drop_at`. If < 0 the music starts at 0 and the summary warns "drop lands at X s instead of Y s"; no detected drop = warning, start 0. Montage beat sync still lands cuts on beats. Log: `music: <file> from <start>s, drop at <t>s` |
| `sfx` | `false` / `true` / list | `true` (auto) | `false` = none. `true`/absent = automatic sound effects when the preset/tone has `auto_sfx` (CC0, `assets/sfx/<role>/`, catalogue `assets/sfx/sfx.json`): `whoosh` 0.1 s before non-cut transitions, `impact` on punch-in zooms and title cards, `hit` on kill/streak callouts, `sting` on death callouts, `rise` ending at `music.drop_at`, `ui` on `step` overlays. Max one per 0.25 s (impact > hit > sting > whoosh > rise > ui), never the same file twice in a row. A list adds manual events on top of the auto ones: `{"role": <role> \| "file": path, "t": s \| "clip": i + "at": s, "volume": 0-1}`. Mixed to `sfx.wav`, ducked under narration like game audio; the OTIO export gets an "SFX" audio track |
| `captions` | string | `"auto"` | `"auto"` = narration lines if any, else the transcript if `analysis` has one, else none. `"none"`, `"transcript"` (mic words from analysis, mapped through cuts and speed), `"narration"` (narration lines), or a path to an `.srt` on the output timeline |
| `caption_style` | string | `"standard"` (config `defaults.caption_style`) | `"accessible"` = 1.4x caption size, max 2 lines, yellow #FFFF00 text on an opaque black box, no outline |
| `auto_callouts` | bool or list of types | preset | callouts for markers inside clips, e.g. `["kill"]` |
| `end_card` | bool | preset | append the profile's end card (link / IP / Discord) |
| `filmcraft` | bool | config `filmcraft.editable` | build an editable FilmCraft project instead of rendering (SKILL.md step 7) |
| `logo` | bool | `true` | watermark the profile logo (skipped with a warning if the file is missing) |
| `thumbnail` | `false` / object | `{}` (auto) | `{"at": output s, "text": "3-5 words", "bake": bool}`. Poster time: `at` (moved off cards/transitions to the nearest safe frame, with a warning), else first kill/death/achievement marker + 0.4 s, else middle of the longest clip. Writes `<name>.jpg` next to the MP4 (text in the title font on the accent box). `bake` puts the poster (no text) as frame 0 of the video; default true when the video is <= 180 s, longer gets the jpg only (summary says so). `render.py <plan> --thumbnail-only` redoes just the jpg from the existing render |
| `story` | object | none | `{"angle", "hook", "moments": [str], "outro"}`, all four required when present. Printed first in the summary; missing = warning for every preset except `montage`. `moments` label chapters when a marker has no label |
| `share` | object | none | `{"titles": [3 str], "description", "hashtags": [str], "post", "tiktok"?}`, written by Claude. Every render writes `<name>.share.md`: Titles (warns > 70 chars), Description (your text, first 3 hashtags, `Chapters:` from markers, then the music credit for bundled CC BY tracks, required by the license), Hashtags (<= 15), Post (X/Discord, warns > 280 chars), TikTok/Reels caption, Files. Chapters follow YouTube rules: 0:00 first, >= 3, each >= 10 s, else none |
| `notes` | any | | free text for yourself; ignored |

## Clips

A **source clip**:

| field | type | default | meaning |
|---|---|---|---|
| `src` | path | plan `source` | another video for this clip |
| `in`, `out` | number | required | source seconds, `0 <= in < out <= duration` |
| `speed` | 0.1-8 | 1 | 0.5 = slow-mo, 2 = double. Audio pitch is kept (atempo) |
| `zoom` | number 1-3 or `[from, to]` | preset `zoom` | static punch-in, or a ramp across the clip |
| `punch` | `{"at": s, "zoom": 1-3}` | auto on kills | instant zoom-in from `at` seconds into the clip (output time) |
| `shake` | bool or 0-1 | off | camera shake for impacts |
| `crop` | `[x, y, w, h]` fractions | none | crop the source first (app demos: zoom into a region; vertical: choose the area) |
| `fit` | `crop` / `pad` / `blur` | preset | how the source fills the canvas |
| `color` | grade name | preset/profile | `none`, `vivid`, `warm`, `cool`, `cinematic`, `bw` |
| `mute` | bool | false | drop this clip's source audio |
| `transition` | name or `{"type", "duration"}` | preset | transition **into** this clip from the previous one (ignored on the first clip) |

**Speed ramps** are consecutive clips over continuous source ranges with different `speed` values and `"transition": "cut"`:
`{"in":10,"out":12}, {"in":12,"out":13,"speed":0.3,"transition":"cut"}, {"in":13,"out":15,"transition":"cut"}`.

A **card clip** (title card, chapter card): `{"card": {"text": "...", "sub": "...", "bg": "#000000"}, "duration": 0.5-15}`.

Transitions: `cut`, `fade`, `fadeblack`, `fadewhite`, `dissolve`, `wipeleft`, `wiperight`, `wipeup`, `wipedown`,
`slideleft`, `slideright`, `slideup`, `slidedown`, `smoothleft`, `smoothright`, `circleopen`, `circleclose`,
`radial`, `pixelize`, `zoomin`, `hblur`, `distance`. Duration must be shorter than both neighbouring clips.
Each transition overlaps two clips and shortens the total by its duration.

## Overlays

| field | meaning |
|---|---|
| `text` | the text; `\n` for line breaks; long lines wrap automatically |
| `style` | `hook` (big, top), `title` (largest, top; centered on title cards), `caption` (bottom; lower-middle when vertical), `callout` (accent box, top), `step` (accent box top-left: "Step 2: ..."), `lower` (lower third) |
| timing | `start` + `end` (output seconds), **or** `clip` (index) + `at` (+ `dur`, default 2.5) relative to that clip's start on the output |
| `position` | override (keep text at the top or bottom; use `upper`/`center` only when it would cover the action): `top`, `upper`, `center`, `lower`, `bottom`, `top-left`, `lower-left` |
| `scale` | size multiplier (default 1) |
| `font` | profile font key: `title`, `body`, `symbol` (for ☠ and other symbols) |

Text fades in and out over 0.15 s. Sizes scale with the canvas, so previews look like the final.

## Narration

`{"text": "...", "start": 1.0}` or `{"text": "...", "clip": 2, "at": 0.5}`. Each line is synthesized once and
cached by its text (`~/.clipforge/tts/`). The renderer warns when a line runs into the next one or past the end. Piper
speaks about 2.5 words per second at speed 1.0. `render.py <plan> --validate --voice` speaks the script and prints
each line's real start-end without rendering video: check timing with it after writing the script.

## Output

`render.py` prints a timeline summary (each clip's start on the output, length, transition, effects) and warnings
(over the preset length, missing hook, missing logo or music). A final render also writes `<name>.otio`
(OpenTimelineIO) with the cuts, speeds, narration and music tracks, plus all markers inside the clips. It also writes `<name>.jpg` (thumbnail), `<name>.share.md`, and `<name>.srt` whenever captions were burned.
