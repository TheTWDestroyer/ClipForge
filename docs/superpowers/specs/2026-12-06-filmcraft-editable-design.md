# FilmCraft editable edits: design

Date: 2026-12-06. Status: draft for approval (builder check done).

## Why

Today ClipForge renders the final MP4 itself, and FilmCraft only gets a rough `.otio` afterwards (cuts, speed,
narration/music audio, markers). Text, captions, colour, zooms, transitions, SFX and title cards are baked into the
MP4 and can't be edited. The user wants to **hand-tweak everything before the video is final**, then tell Claude
"render the final" and have **FilmCraft make the final video**.

## Goals

- With `filmcraft.editable` on in `config.json` and FilmCraft installed, ClipForge builds the whole edit as a
  FilmCraft project where every element is a separate, editable FilmCraft object, and opens it in FilmCraft.
- The user edits and saves in FilmCraft, then asks Claude for the final. ClipForge has FilmCraft export the MP4 to
  the usual output path, then writes ClipForge's usual extras (thumbnail `.jpg`, `.share.md`, `.srt`).
- Works without the MCP bridge or the app running for the build.

## Non-goals

- Edits made in FilmCraft flowing back into the ClipForge plan.
- Building the project live through the MCP bridge (option B, rejected: token cost, deprecated bridge).
- Pixel-identical output to ClipForge's own render. FilmCraft's effects stand in for ffmpeg filters; "close" is fine.

## Anti-goals

- The normal path (setting off, or FilmCraft missing) changing in any way.
- A half-built project silently passed off as complete: anything that can't be mapped is reported by name.

## Approaches (user picked A)

- **A. Headless build, saved project (picked).** A ClipForge script drives FilmCraft's headless engine, saves a
  project file and opens it in the app. The final is a headless export of the saved project. Cheap (one script run),
  doesn't depend on MCP. Cost: the user must save in FilmCraft before asking for the final.
- B. Live through the MCP bridge, tool call by tool call. Rejected: tens of thousands of tokens per edit, and the
  bridge is deprecated.
- C. A's build plus a live export through the open app (so unsaved edits count). Rejected: two export paths for one
  saved keystroke.

## What the spike proved (FilmCraft 0.21.0, headless)

`filmcraft-cli.exe mcp` (no `--bridge`) is a headless engine speaking MCP over stdio. One long-lived process keeps
state, and every `command_run` returns the new ids (`file.import` -> `items`, `timeline.place` -> `clips`
[video, audio], `graphics.newText` -> `clip`, `effects.apply` -> `index`, `captions.add` -> `caption`). All of these
worked: `file.newProject`, `file.import`, `file.newSequence`, `timeline.place` (seconds + `sourceIn`/`duration`),
`graphics.newText`, `captions.newTrack`/`captions.add`, `effects.apply lumetri`, `effects.setParam` motion `scale`
keyframes, `sequence.applyVideoTransition cross_dissolve`, `file.saveAs` (`.fcproj`). Then
`filmcraft-cli run` with `file.open` + `file.exportMedia` produced a correct H.264 with burned captions using NVENC.
`filmcraft-cli run <jsonl>` alone can't be used to build: it has no way to pass returned ids to later lines.
Timeline ticks: 254016000000 per second.

Findings to handle:
- A source smaller than the sequence is not scaled to fill (720p in 1080p sat small and centered).
- `graphics.newText` `position` is the alignment point on the first baseline, not a box: convert ClipForge
  positions, or use `box` (paragraph text) for wrapped text.
- Effect parameter names must come from `effects.list` (lumetri has no `saturation` alias at the index used; use the
  index `effects.apply` returns and the listed param ids).
- The 8 s export took 109 s with the GPU encoder shared with a Steam background recording. Measure without that.

## The design

### Setting and detection

- `config.json` / `config.example.json`: `"filmcraft": {"editable": false, "cli": null}`. `cli` overrides the
  auto-detected path. Detection reuses `setup_check.py`'s `FILMCRAFT_CLIS` list (plus `shutil.which`); move that list
  into `cf.py` so both use it.
- Editable mode applies only when `editable` is true **and** the CLI is found. If it's true but the CLI is missing,
  say so in one line and fall back to the normal render.
- A plan may override per edit: plan key `"filmcraft": true|false`.
- Fix `.mcp.json` to point at the detected install (it points at `%LOCALAPPDATA%`, the user's is under
  `C:\Program Files`). The touch-up flow keeps working as today.

### New script `scripts/filmcraft.py`

```
PY filmcraft.py build <plan> [--format X]   -> <output>/<title>_<preset>[_<format>].fcproj, opens it in FilmCraft
PY filmcraft.py export <plan> [--format X]  -> exports that saved .fcproj to the usual MP4 path + jpg/share/srt
```

Two parts, kept apart so the mapping is testable without FilmCraft:
1. `commands(plan, timeline) -> list of steps`: pure. Each step is `{"id", "params", "as": name?}`; params may
   reference earlier results as `{"$": "name.path"}` (e.g. `{"$": "src0.items.0"}`).
2. A small runner: starts `filmcraft-cli mcp`, does the MCP handshake, runs each step with `command_run`, stores
   results by `as`, substitutes references, stops on the first error with the step and FilmCraft's message.

`timeline` is what `render.py` already computes before encoding: settings (`settings_for`), clip start times and
durations after speed/beat-sync/transitions, narration line timings (cached TTS wavs from `--voice`), the music bed,
SFX events, caption cues, markers. Extract those computations from `render()` into a function both use, so the
FilmCraft project and the MP4 always agree on timing.

### Mapping (ClipForge -> FilmCraft)

| ClipForge | FilmCraft |
|---|---|
| sequence | `file.newSequence` at the plan's format size and fps |
| source clip (`in`/`out`) | `timeline.place` on V1 with `sourceIn` + `duration` |
| `speed` | `clip.speedDuration` |
| `fit` crop / pad | motion `scale` to fill / fit (from source vs canvas size) |
| `fit` blur (vertical from landscape) | the clip twice: lower copy scaled to fill + `gaussian_blur`, upper copy scaled to fit |
| colour grade (`vivid`, `cinematic`, ...) | `lumetri` per clip with fixed values per grade (a table in the script) |
| `zoom` / punch-in on kills | motion `scale` keyframes |
| transitions | `sequence.applyVideoTransition`: fade -> `cross_dissolve`, fadeblack -> dip to black, slides/wipes -> the nearest FilmCraft transition (table) |
| title / end cards | `file.newColorMatte` (card colour) on V1 + text above it |
| overlays (hook, title, callout, step, lower) | `graphics.newText` on V2+ with the profile font, size and colour, positioned top/bottom as ClipForge does; boxes as a `graphics.newShape` layer behind |
| auto callouts | same as overlays (computed by the shared timeline) |
| captions (narration / transcript) | caption track C1 (`captions.newTrack`, `captions.add`, `captions.setStyle` from the profile) |
| narration | each line's cached wav on its own audio track at its start time |
| music | the bed wav ClipForge already builds (trimmed, drop-aligned) on an audio track; ducking as volume keyframes |
| SFX | each event's wav on an SFX track at its time and volume |
| game audio | the linked audio of the V1 clips, at `source_volume` |
| logo | `graphics.newFromFile` with motion position/scale/opacity |
| markers | `markers.add` with type colours |

Anything the script can't map is listed by name at the end of the build ("not in the FilmCraft project: ...").

### Flow in the skill (`SKILL.md` step 7 and `/clipforgeslim` step 6)

When editable mode applies:
1. Validate as today (`--validate --voice`). Skip ClipForge's preview: FilmCraft is the preview.
2. `PY SCRIPTS/filmcraft.py build <plan>`. Tell the user: "It's open in FilmCraft. Change anything, **save**,
   then tell me to render the final."
3. On "render the final": `PY SCRIPTS/filmcraft.py export <plan>`. If the `.fcproj` is older than the build or
   unsaved changes are suspected, nothing can detect that headless; the instruction to save carries it.
4. Export: H.264, the plan's format size, `hardwareEncoding` `auto` when `render.has_nvenc()` says the encoder is
   free, else `off`; captions burned in (the sidecar `.srt` too). Then ClipForge writes the `.jpg` thumbnail and
   `.share.md` from the exported MP4 as it does after its own render.
5. Changes after the final: edit in FilmCraft and export again. Editing the plan and re-building **replaces** the
   FilmCraft project (warn first if the `.fcproj` is newer than the plan, since hand edits would be lost).

### Decisions after review

- **Fonts (user's decision): nothing is installed.** FilmCraft only sees system fonts. Text and captions use the
  profile font's family name when Windows has it installed, otherwise a standard installed font (Arial Bold for
  titles, Arial for body). The build lists each fallback: "title font Bebas Neue not installed: used Arial Bold".
- **Sizes (builder's call, stated to the user): one project per format.** `build <plan> [--format X]` makes one
  `.fcproj` per size, named as the MP4 would be; `export <plan> [--format X]` exports the matching one. A vertical
  cut needs its own layout (blur fill), so one project can't serve both. Hand edits are per project.
- **Extras after hand edits (builder's call, stated to the user):** the `.srt` comes from FilmCraft
  (`exportMedia` `captionSidecar: "srt"`), so it matches edited captions. Chapters in `.share.md` and the thumbnail
  frame still come from the plan; if the exported MP4's length differs from the plan's by more than 1 s, say that
  chapters and the thumbnail may be off.

### Tests

- Unit test (no FilmCraft needed): a small plan through `commands()`: the expected command ids appear in order with
  the right times, references resolve, and an unmappable element is reported.
- Integration test, skipped when the CLI isn't installed: build the smoke plan, check the `.fcproj` exists, export
  2 s, probe the MP4 size and length.

## Left to the builder

- Exact lumetri values per grade, transition name mapping, and how text boxes are drawn (shape layer vs text
  background), checked against `effects.list` and a rendered frame.
- How the shared timeline function is cut out of `render()`.
- Opening the project in the app (`filmcraft.exe <path>` or `file.open` via the bridge when it's running).
- Why the spike's export was slow, and whether to mention it.
