# FilmCraft touch-ups (optional)

FilmCraft (github.com/storytold/filmcraft) is a free desktop NLE with an MCP server. ClipForge wires it in
**bridge mode** (`.mcp.json`):

```
filmcraft-cli mcp --bridge 127.0.0.1:9886     (MCP server, started by Claude Code)
filmcraft --control 9886                       (the app, started by scripts/start_filmcraft.ps1)
```
- Port **9886** is FilmCraft's documented port. 9876 is the Blender MCP add-on's default, which the FilmCraft docs
  say to avoid.
- The app and the bridge share `FILMCRAFT_CONTROL_TOKEN` (64 hex chars). `start_filmcraft.ps1` creates it in your
  user environment. Restart Claude Code once so the MCP server inherits it.
- The CLI isn't on PATH. `.mcp.json` points at the all-users MSI location
  `C:\Program Files\ArtCraft\FilmCraft\filmcraft-cli.exe`. For a per-user install, edit it to
  `%LOCALAPPDATA%\Programs\ArtCraft\FilmCraft\filmcraft-cli.exe`.
- FilmCraft's docs mark bridge mode **deprecated** (it prints a deprecation line and goes away in the next
  release). Their recommended replacement is plain `filmcraft-cli mcp` with Settings > AI agents > "Let AI agents
  use Craft apps" turned on. If the bridge stops working, change `args` in `.mcp.json` to `["mcp"]`.

## Editable mode (`filmcraft.editable`)

With `"filmcraft": {"editable": true}` in `config.json` (or plan key `"filmcraft": true`) and FilmCraft installed,
`scripts/filmcraft.py build <plan>` builds the whole edit as a FilmCraft project with FilmCraft's headless engine (no
app, token or bridge needed), saves `<name>.fcproj` next to where the MP4 goes, and opens it. Every element is its own
FilmCraft object: clips on V1 (speed, fit as Motion scale, blur fill as a blurred copy on V1 under V2, zoom/punch as
scale keyframes, grade as Color Grading), transitions, title cards (colour matte + text), overlays and callouts as
text graphics on V3+, captions on caption track C1, game audio level and ducking, narration lines on A2, the music bed
on A3, SFX on A4+, the logo on the top track, markers. Fonts FilmCraft can't see (not installed in Windows) fall back
to Arial and are listed after the build. `scripts/filmcraft.py export <plan>` exports the **saved** project (H.264,
captions burned in and as `.srt`, GPU encoder when free), then writes the thumbnail and `.share.md` from the plan.
`build` refuses to replace a project saved in FilmCraft since the last build unless `--force`.
`cli` in the config block overrides the detected `filmcraft-cli.exe`.

## Steps (after a final render)

1. Ask: "Open in FilmCraft for touch-ups?" Continue only on yes.
2. Check that the FilmCraft MCP tools exist and respond: call `doc_inspect`. If the tools are missing or the call
   errors (app closed, wrong token, not installed), say so in one line with the fix (`powershell -File
   scripts/start_filmcraft.ps1`, then restart Claude Code if the token was just created) and stop.
3. Import the edit as a timeline. Call `command_list` with filter `import` to find the interchange-import command id
   (FilmCraft imports OpenTimelineIO, FCPXML, FCP7 XML, EDL, AAF). Run it with `command_run` on the render's
   `.otio` file (next to the MP4). The OTIO holds the cuts at source quality, the speed changes, the narration and
   music tracks, and every marker (colour-coded by type).
4. If no timeline import command exists: `media_import` with `paths` = [the final MP4, the source recording(s),
   `narration.wav` and `music.wav` from `output/.clipforge_work/<name>/`]. Then place the final MP4 on V1 with
   `command_run` `timeline.place`.
5. `sequence_inspect` to confirm, then tell the user what is on the timeline. Cards (title/end) are gaps in the
   OTIO: the rendered MP4 has them.

FilmCraft is never required. Any failure here leaves the rendered MP4 as the deliverable.
