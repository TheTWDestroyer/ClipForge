# Polish Pack Implementation Plan (music, SFX, tones, thumbnail, story, share copy)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Invoke the `ponytail:ponytail` skill before writing any code and follow it.

**Goal:** Make every ClipForge video feel finished and ready to post.
- Bundled music with pre-analyzed drops.
- Automatic sound effects.
- Named tone presets.
- A chosen thumbnail baked in as frame 0.
- A story-first plan.
- A ready-to-post text file per render.

**Architecture:**
- Assets ship in the repo under `assets/` and come with JSON catalogs.
- The renderer gains a few plan keys: `tone`, `sfx`, `thumbnail`, `story`, `share`, and `music.start` / `music.drop_at`.
- New logic lives in pure functions with plain-script tests, the same as the existing tests.
- Claude-facing guidance goes in `skills/clipforge/SKILL.md` and `references/`.

**Tech Stack:** Python 3.9+ stdlib, numpy (already used by `music.beats`), ffmpeg.

**Spec:** ideas 1, 3, 4, 5, 6 and 7 from the review of github.com/latent-spaces/brag (2026-12-05):
1. Bundle CC BY music with credits.
2. Music cue sheets: beats + strong cues/drops, so key moments land on a drop.
3. Sound effects (CC0, Kenney.nl): whooshes on transitions, impacts on kill zooms, a sting on deaths, hits on callouts, all automatic.
4. Tone presets (`hype | chill | funny | cinematic | deadpan | caster`) that change pacing, text, transitions and script voice.
5. Thumbnail baked as frame 0, and a `.jpg` written next to the render.
6. Story first (angle, hook, key moments, outro) before choosing clips.
7. Share copy: titles, description, hashtags, chapters from markers, and a short post.

This plan **replaces Task 4 ("Royalty-free starter music") of `2026-12-05-public-release.md`**.

## Global Constraints

- Every bundled asset is redistributable, and its license is recorded:
  - Music is CC BY 4.0 or CC0. CC BY needs a credit line.
  - SFX are CC0.
  - Never bundle Pixabay or YouTube Audio Library files.
- Repo size budget for `assets/`: ≤ 40 MB total (about 10 music tracks of 2-3 min at 128-160 kbps MP3, plus ≤ 2 MB of OGG SFX).
- Your own tracks in `music/<mood>/` always win over bundled ones for the same mood. User folders stay git-ignored.
- No new pip dependencies.
- Old plans render exactly as before: each new key is optional, and auto behaviour follows existing preset flags (described per task).
- Tests are plain scripts (`py -3 tests/test_<x>.py`) that print `<name>: all checks passed`. No network.
- Commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **The user rendered a video with bundled CC BY music, then uploads it** → the music credit line must be in the share file's description, or the upload breaks the license. (Task 6 test: a render with a bundled track has the credit in the share file.)
2. **The drop alignment asks for a music start before 0** (the drop is at 5 s, but the moment is at 20 s of output) → the music starts at 0 with the drop landing early. Don't loop backwards, and say so in the summary. (Task 2 test.)
3. **SFX on a 90-clip montage** → sounds don't stack into noise: at most one SFX per 0.25 s, and the same file is never used twice in a row. (Task 3 test.)
4. **Baking the thumbnail on a long video (20 min)** → it would double encode time. Above 180 s, only the `.jpg` is written unless `thumbnail.bake: true`, and the summary says so. (Task 5 test.)
5. **The thumbnail time lands on a transition or a black card** → choose a frame inside a clip at least 0.3 s from both ends. An explicit `at` inside a transition is moved to the nearest safe frame, with a warning. (Task 5 test.)

---

### Task 1: Bundled music (CC BY / CC0) with credits

**Files:**
- Create: `assets/music/<mood>/*.mp3` (2 per mood: hype, chill, epic, cinematic, lofi), `assets/music/tracks.json`, `assets/music/CREDITS.md`
- Modify: `scripts/cf.py` (`BUNDLED_MUSIC = ROOT/"assets"/"music"`), `scripts/music.py` (`tracks`, `pick_track`, new `credit`), `scripts/setup_check.py` (music check counts bundled tracks too), `music/README.md`, `README.md`
- Test: `tests/test_music.py`

**Interfaces:**
- Produces:
  - `tracks.json`: `[{"file": "hype/<name>.mp3", "mood", "title", "artist", "license": "CC BY 4.0" | "CC0", "source_page", "credit": "Music: <title> by <artist>, <site> (CC BY 4.0)"}]`
  - `music.tracks(mood) -> list[Path]`: the user's tracks if `music/<mood>/` has any, else the bundled tracks.
  - `music.credit(track: Path) -> str | None`: the manifest credit for a bundled track, else None. Your own tracks have no credit, because they aren't in the manifest.

- [ ] **Step 1: Pick the tracks.**
  - Choose 10 from Sascha Ende (ende.app) or another library whose license page states CC BY 4.0 or CC0 and allows redistribution.
  - Save each track's license page URL in `source_page`. Read the page at execution time, and stop and ask the user if it doesn't say CC BY 4.0 / CC0.
  - Mood fit, by ear: hype = 120-150 BPM driving, chill/lofi = 70-95 BPM, epic/cinematic = builds with a clear drop.
  - Re-encode to 160 kbps MP3 if larger (`ffmpeg -i in -b:a 160k out.mp3`) to stay inside the budget.
- [ ] **Step 2: Write the failing test.**
  - With `CLIPFORGE_MUSIC` pointed at an empty temp dir, `tracks("hype")` returns the 2 bundled files and `credit(those[0])` contains "CC BY" or "CC0".
  - With a temp user track in `<tmp>/hype/`, `tracks("hype")` returns only the user's track, and its `credit` is None.
  - Every `tracks.json` entry's file exists. The total size of `assets/` is under 40 MB.
- [ ] **Step 3: Run it.** Expected: FAIL.
- [ ] **Step 4: Implement**, write `CREDITS.md` from the manifest, and update the READMEs: what's bundled, the license, and that the credit must go in video descriptions (Task 6 does this automatically).
- [ ] **Step 5: Run** `tests/test_music.py`, `tests/smoke.py` and pyflakes. Expected: pass.
- [ ] **Step 6: Commit** `feat: bundled CC BY music with credits`.

### Task 2: Music cue sheets and drop alignment

**Files:**
- Modify: `scripts/music.py` (new `cues`, `make_bed` gets `start`), `scripts/render.py` (`music` plan object: `start`, `drop_at`; summary line)
- Create: `assets/music/cues/<stem>.json` for each bundled track (generated, committed)
- Test: `tests/test_music.py` (extend)

**Interfaces:**
- Produces:
  - `music.cues(track: Path) -> dict` returning `{"bpm": float, "beats": [s], "strong": [{"t": s, "strength": 0-1}], "drops": [s]}`.
    - Cached: bundled → `assets/music/cues/<stem>.json`; others → `~/.clipforge/cues/<sha1 of path+mtime>.json`.
    - `strong` = beats whose onset strength is in the top 15% of the track.
    - `drops` = up to 3 times where the 2 s-mean RMS after t exceeds the 4 s-mean before t by the largest ratios (≥ 1.8×), snapped to the nearest beat and at least 8 s apart.
  - `make_bed(..., start: float = 0.0)` seeks `start` seconds into the track before looping and fades.
  - Plan `music` object accepts `"start": s` (seconds into the track) or `"drop_at": s` (output time where the track's first drop should land; becomes `start = drops[0] - drop_at`).
    - If that is < 0: start = 0, with summary warning `drop lands at X s instead of Y s`.
    - If the track has no drops: warn and start at 0.
  - The summary prints `music: <file> from <start>s, drop at <t>s`.
- `beat_sync` (the montage preset) uses `cues()["beats"]` shifted by `start`, so cuts still land on beats when the start moves.

- [ ] **Step 1: Write the failing tests** with a synthetic track: ffmpeg `sine` at -30 dB for 8 s, then a 120 BPM click at -6 dB for 8 s.
  - `cues()` gives bpm within 2 of 120, `drops[0]` within 0.15 s of 8.0, and every `strong` entry is in the loud half.
  - A second call reads the cache: the file's mtime is unchanged and no ffmpeg runs (patch `subprocess.run`).
  - `drop_at: 3` → start 5.0. `drop_at: 12` → start 0, plus a warning (Review Focus 2).
  - A montage with `drop_at` still has cuts on beats: reuse the existing smoke beat assertion with a start offset.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement** on top of the existing `beats()` onset envelope. Reuse its decode and add an RMS pass at the same hop.
- [ ] **Step 4: Generate the committed cue files.** Run `py -3 scripts/music.py --cues-all` (new flag) for the bundled tracks and listen-check one drop per mood. If a drop is wrong, the track stays without drops (remove them from its cue file) rather than shipping a bad cue.
- [ ] **Step 5: Update docs.**
  - SKILL step 6: "For short-highlight/trailer/montage, set `music.drop_at` to the start of the strongest moment (the hook or first must-include kill)."
  - Schema rows for `start` / `drop_at`.
- [ ] **Step 6: Run the tests and commit** `feat: music cue sheets and drop alignment`.

### Task 3: Sound effects

**Files:**
- Create: `assets/sfx/<role>/*.ogg`, `assets/sfx/sfx.json`, `assets/sfx/CREDITS.md`, `scripts/sfx.py`
- Modify: `scripts/render.py` (collect SFX events; a mix input), `scripts/presets.json` (`auto_sfx`: true for short-highlight, montage, trailer; false for showcase, tutorial), `skills/clipforge/references/edit-plan-schema.md`
- Test: `tests/test_sfx.py`, plus a smoke check

**Interfaces:**
- Roles (folder names): `whoosh` (transitions), `impact` (punch-ins, title cards), `hit` (kill callouts), `sting` (death callouts), `rise` (pre-drop or hook), `ui` (step overlays in tutorials).
- `sfx.json`: `[{"file": "impact/x.ogg", "role", "duration", "bright": "warm" | "balanced" | "bright"}]`. Computed once by `py -3 scripts/sfx.py --catalog` from spectral centroid; the threshold is chosen in Step 3.
- Produces:
  - `sfx.pick(role: str, n: int, seed) -> list[Path]`: n files for a role, never the same file twice in a row, warm/balanced first.
  - `sfx.events(clips, starts, transitions, punches, callouts, overlays, s) -> list[dict]`, returning `[{"t", "role", "file", "volume"}]` sorted by t:
    - A non-cut transition → whoosh at `transition_start - 0.1`.
    - A punch → impact at the punch time.
    - A callout of type kill/streak → hit. A death callout → sting.
    - A `step` overlay → ui.
    - A `music.drop_at` → rise ending at that time.
    - Then thin: drop any event < 0.25 s after the previous kept one, keeping the higher-priority role (impact > hit > sting > whoosh > rise > ui).
  - Plan key `sfx`: `false` (none), `true`/absent (auto if the preset's `auto_sfx` is on), or a list of manual events `{"role" | "file", "t" | ("clip", "at"), "volume"}` that are added to the auto events.
  - Preset key `sfx_volume` (default 0.6).
- Mix:
  - Render all events into `sfx.wav` with `adelay`, the same way `build_narration` does.
  - Add it as one more `amix` input in the final pass at `sfx_volume`, ducked by narration with the same sidechain as game audio.
  - The OTIO export gets an "SFX" audio track.

- [ ] **Step 1: Choose the SFX.**
  - Download Kenney CC0 packs ("Impact Sounds", "Interface Sounds", "Sci-fi Sounds"; check each pack page says CC0).
  - Pick 4-8 files per role, ≤ 2 MB total. Kenney has few whooshes: if no suitable whoosh exists, make 3 from filtered noise with ffmpeg (`anoisesrc` + `afade` + a `bandpass` sweep) and mark them as `"source": "generated"` in the catalog.
  - Write `CREDITS.md`.
- [ ] **Step 2: Write the failing tests** for `sfx.events` and `pick`, built from hand-made clip/start/callout lists:
  - A fade transition at 10 s → a whoosh at 9.9.
  - A punch at 4.0 and a kill callout at 4.1 → only the impact remains (thinning).
  - 90 cuts with callouts every 0.1 s → no two events closer than 0.25 s, and no repeated consecutive file (Review Focus 3).
  - `sfx: false` → [].
  - Smoke: the short-highlight render with `auto_sfx` produces `.clipforge_work/<name>/sfx.wav`, and `volumedetect` on the final file shows max_volume ≤ -0.5 dB (the limiter still holds).
- [ ] **Step 3: Run.** Expected: FAIL. Then implement `scripts/sfx.py` and the render wiring.
- [ ] **Step 4: Run** the tests, the smoke test and pyflakes. Expected: pass. Watch one preview and confirm by ear that the SFX are audible but under the game audio.
- [ ] **Step 5: Commit** `feat: automatic sound effects`.

### Task 4: Tone presets

**Files:**
- Create: `scripts/tones.json`, `skills/clipforge/references/tones.md`
- Modify: `scripts/render.py` (`settings_for` merges the tone; `PLAN_KEYS`; validate), `skills/clipforge/SKILL.md` (step 1 extracts the tone; the script uses it), `config.example.json` (`defaults.tone: ""`)
- Test: `tests/test_tones.py`

**Interfaces:**
- Produces: the plan key `tone`. In `settings_for`, the merge order is preset → profile `color_grade` → **tone** → plan `settings` (so explicit settings still win).
- `tones.json` maps each tone to preset-key overrides only (keys from presets.md), plus `"narrator"` and `"pace"` strings that Claude reads:

| tone | transition | zoom | color | text | auto_sfx / sfx_volume | music mood | pace (clip length) |
|---|---|---|---|---|---|---|---|
| hype | cut, punch_kills on | 1.12 | vivid | uppercase, text_scale 1.3 | on / 0.7 | hype | 1.5-4 s |
| chill | fade 0.8 | 1.0 | warm | mixed case | off | chill / lofi | 5-10 s |
| funny | cut, slideup on reactions | 1.0 | vivid | uppercase | on / 0.6 | hype | 2-6 s, freeze-frame-friendly |
| cinematic | fadeblack 0.8 | [1.0, 1.08] ramps | cinematic | mixed case, text_scale 1.0 | rise + impact only / 0.5 | cinematic / epic | 4-8 s |
| deadpan | cut | 1.0 | none | lower case, small | off | none or chill at 0.15 | 3-6 s, holds after the joke |
| caster | cut + whoosh | 1.1 | vivid | uppercase, lower-thirds | on / 0.6 | hype at 0.25 under the voice | 2-5 s |

- The "uppercase / lower case / mixed case" column needs a `caption_style.case` override applied through the existing profile `caption_style`. Add a `case` key: `upper`, `lower` or `none`. The old `uppercase: true` is still read as `upper`.
- `references/tones.md`: per tone, the hook style, narration voice with 2 example lines, outro style, and when to use it. Same shape as brag's `tones.md`, written for gaming.

- [ ] **Step 1: Write the failing tests.**
  - `settings_for({"preset": "showcase", "tone": "cinematic", ...})["transition"] == {"type": "fadeblack", "duration": 0.8}` and `["color"] == "cinematic"`.
  - Adding `settings: {"color": "none"}` gives color `none` (plan settings win).
  - An unknown tone → CFError listing the tones.
  - `caption_style` `case: "lower"` lowers the caption text. Test the `text_filter` output contains the lowered text file content.
- [ ] **Step 2: Run.** Expected: FAIL. **Step 3: Implement.** **Step 4: Run** the tests and the smoke test.
- [ ] **Step 5: Update SKILL step 1.** Infer the tone from wording ("funny" → funny, "chill" → chill, "epic/cinematic" → cinematic, "like a caster/commentator" → caster, "deadpan/dry" → deadpan, otherwise hype for kills/montage and chill for builds). The tone's `narrator` replaces the profile narrator unless the user described one.
- [ ] **Step 6: Commit** `feat: tone presets`.

### Task 5: Thumbnail (jpg + baked frame 0)

**Files:**
- Modify: `scripts/render.py` (after the final encode: `pick_thumbnail_time`, `write_thumbnail`, optional bake), `skills/clipforge/references/edit-plan-schema.md`, `skills/clipforge/SKILL.md` step 7
- Test: `tests/test_thumbnail.py`, plus a smoke check

**Interfaces:**
- Plan key `thumbnail`: `false`, or `{"at": output_s?, "text": str?, "bake": bool?}`. The default is `{}` (auto).
- Produces:
  - `pick_thumbnail_time(clips, starts, durs, transitions, marks_by_clip, hook_end) -> float`.
    - Order: the explicit `at` (moved to the nearest safe point if unsafe); else the first kill/death/achievement marker time inside a clip + 0.4 s; else the middle of the longest clip.
    - "Safe" = inside a source clip, ≥ 0.3 s from either end and outside any transition overlap. Card clips are never chosen.
  - `write_thumbnail(final_mp4, t, out_jpg, text, s)`: a full-res frame at t (`-q:v 2`), with optional `text` drawn in the profile title font, 2 lines max, using the `hook` style at 1.3× and the accent box. The result goes to `<name>.jpg` next to the MP4.
  - Bake: if `bake` is true, or unset and total ≤ 180 s, re-encode the final video with `overlay=enable='eq(n,0)'` of the jpg (without text, so frame 0 matches the video), audio copied. Write to `<name>.tmp.mp4`, check its duration and frame count equal the original, then replace the original. The summary says `thumbnail: <t>s (baked)` or `(jpg only: video > 180 s)`.

- [ ] **Step 1: Write the failing tests.**
  - `pick_thumbnail_time` on a hand-made timeline:
    - A kill at clip 2 → its time + 0.4.
    - An `at` inside a 0.5 s fade → moved outside it, with a warning.
    - Only cards and one 0.4 s clip → falls back to that clip's middle.
  - Smoke:
    - The short-highlight final has `smoke_short-highlight.jpg`.
    - Frame 0 of the MP4 differs from frame 1 by a mean absolute pixel difference < the difference between frame 0 and the original first frame, i.e. frame 0 is the poster.
    - Frame count and duration are unchanged.
    - A plan with a 200 s total (pad with a long clip from a looped testsrc) → no bake, jpg only (Review Focus 4).
- [ ] **Step 2: Run.** Expected: FAIL. **Step 3: Implement.** **Step 4: Run** the tests and the smoke test.
- [ ] **Step 5: Update SKILL step 7.** Look at the `.jpg`. For YouTube, add `thumbnail.text` (3-5 words, the hook) and re-render with `--thumbnail-only` (a new flag that skips video and only redoes the jpg).
- [ ] **Step 6: Commit** `feat: thumbnail jpg and baked frame 0`.

### Task 6: Story first and share copy

**Files:**
- Modify: `scripts/render.py` (plan keys `story`, `share`; validate; summary; new `chapters` and `write_share`), `skills/clipforge/SKILL.md` (step 5 "Story first", step 7 share file), `skills/clipforge/references/edit-plan-schema.md`
- Test: `tests/test_share.py`, plus a smoke check

**Interfaces:**
- Plan key `story`:
  - Shape: `{"angle": str, "hook": str, "moments": [str], "outro": str}`.
  - Validate: when present, all four are present and every value is a non-empty string or list of strings. A missing `story` is a warning for presets other than montage ("write the story first").
  - The summary prints it first.
- Plan key `share`: `{"titles": [3 str], "description": str, "hashtags": [str], "post": str, "tiktok": str?}`, written by Claude.
- Produces:
  - `chapters(clips, starts, total, marks_by_clip, story) -> list[(float, str)]`.
    - YouTube rules: the first chapter at 0:00, at least 3 chapters, each ≥ 10 s. Return `[]` if those can't be met.
    - Labels come from the marker labels in the clip ("First blood", "Diamonds!"), else from `story.moments[i]`; the 0:00 chapter is "Intro".
  - `write_share(out_mp4, plan, chapters, music_credit, sfx_credit_needed) -> Path` writes `<name>.share.md` with these sections:
    - **Titles** (3, ≤ 70 chars, with a warning if longer)
    - **Description** (Claude's text, then `Chapters:` lines `0:00 Intro`, then the `Music:` credit line(s) from Task 1)
    - **Hashtags** (≤ 15 for YouTube; the first 3 also appear in the description per YouTube's display rule)
    - **Post** (for X/Discord, ≤ 280 chars, with a warning)
    - **TikTok/Reels caption**
    - **Files** (the MP4, the jpg, the srt if captions exist)
  - Write a `<name>.srt` next to the MP4 whenever captions were burned, using the existing caption list, so the user can upload real captions too.

- [ ] **Step 1: Write the failing tests.**
  - `chapters()` on a 60 s timeline with markers at 12 s and 31 s → `[(0, "Intro"), (12, …), (31, …)]`.
  - A 25 s Short → [] (it can't fit 3 × 10 s).
  - A render with a bundled CC BY track → the share file's Description contains the exact `credit` string (Review Focus 1).
  - A plan without `share` → the share file still has Chapters, the credits and Files sections, plus a note that titles weren't written.
  - The `.srt` exists and parses: index lines, `-->` lines, monotonically increasing times.
- [ ] **Step 2: Run.** Expected: FAIL. **Step 3: Implement.** **Step 4: Run** the tests and the smoke test.
- [ ] **Step 5: Update SKILL.**
  - Step 5 begins "**Story first.** Before choosing clips, write `story`: the angle (what makes this session worth watching), the hook (first 2 s), 2-4 key moments (from markers/frames) and the outro. Then choose clips that tell it." The narration script follows the story beats.
  - Step 7: "Write `share` (titles in the tone, a description that adds context and doesn't repeat the title, hashtags: the game, the genre, #shorts for vertical, the brand), render, then show the share file path."
  - If the trending lookup (public-release plan, Task 6) ran, use its title patterns and top tags here.
- [ ] **Step 6: Commit** `feat: story-first plans and share copy`.
