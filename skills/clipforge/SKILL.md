---
name: clipforge
description: Turn gameplay and screen recordings (OBS, Steam Game Recording, NVIDIA Instant Replay/Highlights, any video) into finished edited videos - highlights, montages, showcases, trailers, tutorials. Finds the footage, finds the moments (game logs, Steam timeline, hotkey markers, audio peaks, frames), writes an edit plan and renders it locally with ffmpeg. Use for "/clipforge ...", "make a highlight/montage/short/trailer from my recording", "edit my last session".
argument-hint: "make a 45s vertical highlight from my last Minecraft session, only kills, hype music, narrator intro [--no-preview]"
---

# ClipForge

You edit videos by writing an **edit plan (JSON)** and running the Python engine. Never hand-write long ffmpeg
commands: change the plan and re-render.

- Scripts: `${CLAUDE_SKILL_DIR}/../../scripts/` (below: `SCRIPTS`). Below, `PY` means `py -3` on Windows and `python3` elsewhere (on Windows the bare
  `python` may be the Microsoft Store stub). Hotkey markers are Windows-only; on macOS/Linux use OBS chapter markers or
  Steam's marker key.
- References (read when you need them, not up front): `${CLAUDE_SKILL_DIR}/references/`
  - `edit-plan-schema.md`: every plan field (read before writing a plan)
  - `presets.md`, `profile-schema.md`, `marker-schema.md`, `sources.md`, `ffmpeg-recipes.md`, `filmcraft.md`, `trending.md`

## 0. First use

If `~/.clipforge/setup_ok` does not exist (or `config.json` is missing; it is git-ignored and personal, and
`config.example.json` is the template): run `PY SCRIPTS/setup_check.py`. On `FAIL`, suggest running the installer first (`install.ps1` on Windows: `powershell -ExecutionPolicy Bypass -File install.ps1`; `install.sh` elsewhere: `sh install.sh`), then show the manual fix lines and stop.
If config paths look wrong or empty, run `PY SCRIPTS/setup_check.py --write-config` (auto-detects OBS / Steam / NVIDIA /
Minecraft folders and the Minecraft name), show the user what it found, and fix `config.json` together with them.
Then create `~/.clipforge/setup_ok`. Warnings (no music, no FilmCraft) do not block: mention them once.

## 1. Understand the request (at most 1-2 questions)

Extract: footage (path, recording id, "my last session", a game), preset, target length, profile (+ brand),
export format, music mood, narration (on unless the user says "no voice"/"no narration", or config
`defaults.narration` is false), marker filters ("only kills", "no deaths", "funny deaths montage"), `--no-preview`.
Captions are on by default; "no captions" -> `captions: "none"`; "bigger captions" / "accessible captions" -> `caption_style: "accessible"`.
Export format (`"format"` in the plan): YouTube/landscape/1080p -> `youtube`, 2K/1440p -> `2k`, 4K -> `4k`,
Shorts/Reels/TikTok/vertical -> `shorts`/`reels`/`tiktok`. No format -> the preset's own size (config `defaults.format`
if set). Several sizes asked ("YouTube and a Short") -> one plan, render once per `--format`.
Infer before asking: vertical/short/TikTok/Shorts -> `short-highlight`; montage/kills/frags -> `montage`;
build/print/timelapse/showcase -> `showcase`; trailer/server ad -> `trailer`; tutorial/how-to/demo -> `tutorial`.
**Any game works.** Profile = the `profiles/*.json` whose `game_match` is in the game name (`analyze.py` picks it
automatically from Steam/NVIDIA game names); a server name (EtherealMC, SkyDreamsMC) -> `minecraft` + brand.
If the game has no profile yet (e.g. Rust, Valorant, Fortnite), create `profiles/<game>.json` by copying
`default.json` and setting `name`, `game_match` (as in the Steam/NVIDIA game name), `narrator`, `callouts`,
`marker_callouts` wording and `music_moods` to fit that game; tell the user in one line. Style it after the game too:
`colors` from its HUD/menus (`accent` = its signature color, e.g. Helldivers 2 yellow, Rust rust-red; keep `text`
light with a dark `outline` so it reads over gameplay), and `fonts.title` = a free Google Font (OFL) that evokes the
game's UI, never the game's own font: download it with
`curl -fL --create-dirs -o profiles/assets/fonts/<File>.ttf https://raw.githubusercontent.com/google/fonts/main/ofl/<family>/<File>.ttf`
(file names are listed at `https://github.com/google/fonts/tree/main/ofl/<family>`) and set
`"title": "assets/fonts/<File>.ttf"`. Change `body` only for a very legible font; keep `symbol`. If the download
fails, leave `"title": "title"` (Impact); a font file that later goes missing renders as Arial Bold. Keep `marker_sources` generic
(hotkey_log, obs_chapters, steam_timeline, overlap). OBS files carry no game name: identify the game from the frames
and pass `--profile`.
**Tone** (plan `tone`): "funny" -> `funny`, "chill" -> `chill`, "epic"/"cinematic" -> `cinematic`, "like a
caster/commentator" -> `caster`, "deadpan"/"dry" -> `deadpan`, otherwise `hype` for kills/montage and `chill` for builds.
Config `defaults.tone` is used when the user implies none. The tone's `narrator` replaces the profile narrator unless
the user described one; follow its `pace` when choosing clip lengths; see `references/tones.md`.
**Trending** (optional): on "trending style" / "what's popular" / "optimize for YouTube", read `references/trending.md`, run
`PY SCRIPTS/trending.py --query "<game>"` and show the resulting preset/length/hook/title picks in the plan summary.
Ask only when the preset or length is truly unclear. Use one question with options, never more than two.

## 2. Find the footage

- Path given: use it.
- "My last session" / "last <game> session": `PY SCRIPTS/footage.py latest --game <profile game_match>`.
  It returns `recording` + `alternatives` (newer OBS files have no game name). If an alternative is newer, analyze it
  too, quickly (`--no-frames`), and pick the one whose markers/logs fit the game. Tell the user which file you used.
- To browse: `PY SCRIPTS/footage.py list [--game X] [--source obs,steam,nvidia]`.
Steam recordings are stitched to MP4 automatically (stream copy) by analyze/prepare.

## 3. Analyze

`PY SCRIPTS/analyze.py "<path or recording id>" --profile <p> [--brand B] [--transcribe]`
- `--transcribe` for tutorials, "auto-captions", or when the user talks on mic and wants captions.
- Long recordings (>30 min) skip scene detection unless `--scenes`. Use `--every 5` (or more) for hours of footage.
It prints the analysis.json path, marker counts, and contact-sheet paths.

## 4. Review: actually look

1. Read `analysis.json`: `markers`, `candidates` (marker-anchored windows with pre/post-roll, `must_include`, `score`),
   `action_moments`, `silences`, `scene_cuts`, `transcript`.
2. **Open every contact sheet image** (Read tool). Each tile shows its time (`12m34.0s`) and a marker letter
   (K kill, D death, A achievement, M manual, H highlight). Judge what is visually interesting: finished builds,
   big fights, scenic shots, clear action. Open single frames (`frames/f_*.jpg`) for close calls.
3. Vision markers (`source: vision_detect`) are low-confidence: confirm them in the frames before trusting them.

## 5. Choose clips (selection rules)

- **Story first.** Before choosing clips, write `story`: the angle (what makes this session worth watching), the hook (first 2 s), 2-4 key moments (from markers/frames) and the outro. Then choose clips that tell it. The narration script (step 6) follows these beats.
- **Markers are anchors.** Build clips around them with the profile's pre/post-roll (`candidates` already applied it:
  kill 4 s before / 2 s after, death 5/1, achievement 2/3, manual 5/3). Trim or extend by what the frames show.
- **Manual markers (hotkey, Steam Ctrl+F12, OBS chapters) are must-include**, unless the user says otherwise.
- Apply the user's filters by marker `type` ("only kills" -> kill; "no deaths" -> drop death; "funny deaths" -> death).
- Fill the remaining time with the best moments from the frames and `action_moments`.
- Hit the target length within about 10%. Sum clip lengths / speed, minus transition overlaps. Order clips
  chronologically unless a hook works better first (short-highlight: strongest moment first, or a hook overlay).
- Tutorial: cut the `silences` (dead air) out, use `step` overlays ("Step 1: ..."), and `captions: "transcript"`.
- Montage: many short clips (2-5 s) on cuts. The preset snaps cuts to the music beat and adds callouts itself.

## 6. Write the plan

Read `references/edit-plan-schema.md`, then write `<analysis output_dir>/<name>.plan.json` with `"analysis"` pointing at
the analysis.json (this enables auto callouts, punch-in zooms on kills, and transcript captions).
Run `PY SCRIPTS/render.py <plan> --validate` and fix every error.
SFX are automatic for short-highlight/montage/trailer. Add a manual `sfx` event only for a moment that needs one (e.g. an `impact` on a reveal), or `sfx: false` for a calm edit.
For short-highlight/trailer/montage, set `music.drop_at` to the start of the strongest moment (the hook or the first must-include kill). Check the summary for a "drop lands at X s instead of Y s" (or no-drop) warning and adjust `drop_at` or the track.

### Narration script (you write it)

When narration is on, write the voice-over script yourself, from what you actually saw and know: marker labels
(death messages, advancement names, your tags), the frames, the transcript, the game, brand and end card.
- Voice: the plan tone's `narrator` voice (references/tones.md), else the profile's `narrator` persona. The user's wording ("funny", "serious", "like a caster") overrides it.
- Shape: a hook line at 0-2 s, then one line per key clip that adds what the picture doesn't say (context, stakes,
  a joke), and an outro / call to action (brand, IP, "subscribe") over the last clip or end card. Leave gaps:
  silence on the big moments lets the game audio land. Never describe what is plainly on screen.
- Length: one sentence per line, ~2.5 words per second of space. Montage: hook + outro only.
- Place lines clip-relative (`{"text", "clip": i, "at": s}`) so they follow cut changes.
- Then run `PY SCRIPTS/render.py <plan> --validate --voice`: it speaks every line (cached for the render) and prints
  each line's real start-end. Fix every overlap / past-the-end warning by shortening lines or moving them.
- Show the script in the summary (step 7) so the user can change words before the final render.

## 7. Summary -> preview -> final

**FilmCraft editable mode.** If `PY SCRIPTS/filmcraft.py editable <plan>` prints `yes`, replace steps 2-4 below with:
validate with `--validate --voice`, skip the preview, run `PY SCRIPTS/filmcraft.py build <plan>` (once per extra
`--format`), show the summary and any "not in the FilmCraft project" line, and tell the user: "It's open in FilmCraft.
Change anything, **save**, then tell me to render the final." On that request: `PY SCRIPTS/filmcraft.py export <plan>`,
then steps 5-6. Plan changes later: `build` again; if it refuses because the project was edited in FilmCraft, ask
before adding `--force` (it replaces their hand edits).

1. Show a short summary: preset/profile, total length, each clip (time range, why: marker labels / what the frames
   showed), markers used vs skipped, music mood, narration lines.
2. Unless `--no-preview` (or config `defaults.preview: false`): `PY SCRIPTS/render.py <plan> --preview`.
   Grab 3-4 frames from the preview (`ffmpeg -ss T -i preview.mp4 -frames:v 1 f.png`) and look at them: text
   readable and on screen, zooms sensible, nothing black. Fix the plan and re-preview if needed.
3. Before the final, finish the plan (one final render, not two): write `share` in the plan's tone (3 titles in the
   tone, a description that adds context and doesn't repeat the title, hashtags: the game, the genre, #shorts for
   vertical, the brand; if a trending lookup ran earlier, use its title patterns and top tags), and for YouTube set
   `thumbnail.text` (3-5 words, the hook) after checking the preview's `.jpg`.
4. Final: `PY SCRIPTS/render.py <plan>` (`--format 4k`, `--format shorts`... for each extra size; text, zooms and
   callouts scale to the size, and a landscape edit exported vertical fills the frame with a blurred background). Output goes to `output/` next to the source (stitched Steam footage:
   `~/Videos/ClipForge`). An `.otio` timeline with markers is written next to the MP4.
5. Look at the `.jpg`. To change only its text, edit `thumbnail.text` and run `PY SCRIPTS/render.py <plan> --thumbnail-only`
   (redoes the jpg of the newest render). Show the user the `.share.md` path. Bundled music's credit is already in it
   (description, post and TikTok caption): tell them to keep it.
6. Report the MP4 path, its length, and anything skipped (no music tracks, missing logo...).
   For changes ("shorter", "no music", "swap clip 3"), edit the plan and re-render. Don't re-analyze.

## 8. FilmCraft touch-ups (optional)

Offer once: "Open in FilmCraft for touch-ups?" If yes, follow `references/filmcraft.md`. If FilmCraft tools
(`mcp__plugin_clipforge_filmcraft__*` or similar) are missing or error, say FilmCraft isn't running/installed
(start it with `powershell -File SCRIPTS/start_filmcraft.ps1`) and stop there. Never block on it.

## Rules

- Everything runs locally. edge-tts is the only online step, and only when the profile or user picks it.
- Never delete or modify source recordings. Write only under the output folders and `~/.clipforge/`.
- Errors from scripts are plain text with a fix: read them and correct the plan. Don't bypass the engine.
