# FilmCraft Editable Edits Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** With `filmcraft.editable` on, ClipForge builds the whole edit as an editable FilmCraft project, opens it, and on request has FilmCraft export the final MP4 plus ClipForge's extras.

**Architecture:** `render.py`'s planning half (settings, clips, timing, narration, music, captions, overlays, SFX) is cut out into two functions that both the ffmpeg render and the new FilmCraft builder use. A pure mapper turns that into a list of FilmCraft command steps with references to earlier results; a small runner plays them through one headless `filmcraft-cli mcp` process over stdio and saves a `.fcproj`. Export is `filmcraft-cli run` (`file.open` + `file.exportMedia`).

**Tech Stack:** Python 3 stdlib (subprocess, json), ffmpeg/ffprobe, FilmCraft 0.21 CLI (`C:\Program Files\ArtCraft\FilmCraft\filmcraft-cli.exe`).

**Spec:** `docs/superpowers/specs/2026-12-06-filmcraft-editable-design.md`

## Global Constraints

- Setting off, or FilmCraft missing: ClipForge's behaviour and output are unchanged (smoke test stays green untouched).
- No new dependencies. Tests are plain scripts run as `py -3 tests/<file>.py`, printing `<name>: all checks passed` (house style; there is no pytest).
- Config: `"filmcraft": {"editable": false, "cli": null}`; plan key `"filmcraft": true|false` overrides `editable`.
- Timeline ticks: `254016000000` per second.
- Fonts: never installed. Use the profile font's family name only if `fonts.list` reports it; else `Arial Bold` (title role) / `Arial` (body role); each fallback is reported.
- One `.fcproj` per format, named like the MP4 with `.fcproj`: `<title>_<preset>[_<brand>][_<format>].fcproj` (same stem as `default_output`, never `unique()`-suffixed: a rebuild replaces it).
- Rebuild over a `.fcproj` newer than the plan file: refuse unless `--force`, message: `the FilmCraft project has edits newer than the plan: <path>. Rebuilding replaces them; run again with --force to do it.`
- Export: `hardwareEncoding` `"auto"` when `render.has_nvenc()` else `"off"`; `burnCaptions: true`; `captionSidecar: "srt"`; `format: "h264"`; the format's width/height.
- Anything unmapped is listed after the build: `not in the FilmCraft project: <item>, <item>`.
- Code written for this plan follows the `ponytail:ponytail` skill (CLAUDE.md).

## Review Focus

- A source whose size differs from the canvas (720p into 1080p, 16:9 into vertical) must fill/fit like ClipForge's `fit`: test in Task 3 (`motion scale` value for 1280x720 into 1920x1080 crop = 150).
- The FilmCraft process dies or a command fails mid-build: the runner stops, names the step and FilmCraft's message, and leaves no `.fcproj` behind (save is the last step): test in Task 2.
- Paths with spaces and non-ASCII (`F:\Recording stuff\...`) must survive JSON and the CLI: Task 2 runner test uses a path with a space.
- Narration on but `--voice` never run: the TTS wavs aren't cached. `build` voices them itself (same `voice_lines` call render uses): covered by Task 1's shared `media()`.
- User asks for the final without having saved: export reads the last saved `.fcproj`; `export` prints the project's saved time so the user can spot it: Task 5 step.

---

### Task 1: Share the planning half of `render()`

**Files:**
- Modify: `scripts/render.py` (`render()` ~line 925-1075)
- Test: `tests/test_timeline.py` (new)

**Interfaces:**
- Produces:
  - `prepare(plan_path, fmt=None, log=print) -> dict` with keys `plan, s, clips, src, marks, track, mood, mopt, mstart, drop_out, warnings` (everything `render()` computes before `est = ...`, including punch, beat sync and the end card).
  - `media(prep, starts, total, work, log=print) -> dict` with keys `narr` (Path|None), `narr_lines` (list of `{"text","start","dur","wav"}`), `bed` (Path|None), `caps`, `subs`, `texts` (placed overlays + captions + auto callouts, as `render()` builds them), `fx` (events `{"t","role","file","volume"}`), `fx_wav`.
  - `render()` calls both; its output is byte-for-byte the same plan summary and the smoke test passes unchanged.

- [ ] **Step 1: Write the failing test** `tests/test_timeline.py`: build the smoke fixtures the way `tests/smoke.py` does (synthetic 60 s recording, minecraft test profile, `CLIPFORGE_CONFIG`), then:
```python
p = render.prepare(plan_path)
assert [c.get("in") for c in p["clips"][:3]] == [1, 17, 40]
assert p["s"]["width"] == 1080 and p["s"]["height"] == 1920   # short-highlight
starts, total = render.timeline(p["clips"], [render.clip_len(c) for c in p["clips"]], p["s"])
m = render.media(p, starts, total, work)
assert m["narr_lines"] and all(Path(l["wav"]).is_file() for l in m["narr_lines"])
assert any(t["text"] == "Wait for it..." for t in m["texts"])
print("timeline: all checks passed")
```
- [ ] **Step 2:** `py -3 tests/test_timeline.py` -> fails with `AttributeError: module 'render' has no attribute 'prepare'`.
- [ ] **Step 3:** Move the code into `prepare()` and `media()` unchanged; `render()` keeps validate-only, thumbnail-only, segments, the encode and the extras.
- [ ] **Step 4:** `py -3 tests/test_timeline.py` and `py -3 tests/smoke.py` -> both `all checks passed`.
- [ ] **Step 5:** Commit `refactor: split render planning into prepare() and media()`.

### Task 2: FilmCraft session and step runner

**Files:**
- Create: `scripts/filmcraft.py`
- Modify: `scripts/cf.py` (add `FILMCRAFT_CLIS`, `filmcraft_cli(cfg) -> Path|None`), `scripts/setup_check.py:23-24,157` (use them)
- Test: `tests/test_filmcraft.py` (new)

**Interfaces:**
- Produces:
  - `cf.filmcraft_cli(cfg) -> Path|None`: `cfg["filmcraft"]["cli"]` if set and a file, else `shutil.which("filmcraft-cli")`, else the first existing `FILMCRAFT_CLIS` entry.
  - `filmcraft.Session(cli: Path)`: context manager; starts `<cli> mcp`, MCP `initialize` + `notifications/initialized`; `run(cid: str, params: dict) -> dict` calls tool `command_run`, returns the parsed JSON result, raises `CFError(f"FilmCraft {cid}: {message}")` on `isError`/JSON-RPC error/EOF.
  - `filmcraft.resolve(params, results: dict) -> params`: replaces every `{"$": "name.a.0"}` (anywhere, nested) with that path in `results[name]`; unknown name -> `CFError`.
  - `filmcraft.run_steps(steps: list[dict], session) -> dict`: steps are `{"id", "params", "as"?}`; resolves, runs, stores results under `as`; on failure re-raises with `step <n> (<id>)` prefixed.

- [ ] **Step 1: Write failing tests** (no FilmCraft needed: a `FakeSession` whose `run` records calls and returns canned results):
```python
r = filmcraft.resolve({"item": {"$": "src.items.0"}, "xs": [{"$": "t.clip"}]}, {"src": {"items": [7]}, "t": {"clip": 9}})
assert r == {"item": 7, "xs": [9]}
res = filmcraft.run_steps([{"id": "file.import", "params": {"paths": ["F:/Recording stuff/a b.mkv"]}, "as": "src"},
                           {"id": "timeline.place", "params": {"item": {"$": "src.items.0"}}}], fake)
assert fake.calls[1] == ("timeline.place", {"item": 1})
# failure stops the run and names the step
fake.fail_on = "timeline.place"
try: filmcraft.run_steps(steps, fake); raise AssertionError
except CFError as e: assert "step 2 (timeline.place)" in str(e)
```
Plus, only when `cf.filmcraft_cli({})` finds the CLI: a real `Session` runs `file.newProject {"name":"t"}` and returns `{"name": "t", ...}`.
- [ ] **Step 2:** run -> fails (`No module named 'filmcraft'`).
- [ ] **Step 3:** Implement. Read stdout lines until the response with the request's id (skip notifications). stderr to DEVNULL.
- [ ] **Step 4:** `py -3 tests/test_filmcraft.py` and `py -3 tests/test_platform.py` (setup_check users) -> pass.
- [ ] **Step 5:** Commit `feat: FilmCraft headless session and step runner`.

### Task 3: Map video, cards and transitions to steps

**Files:**
- Create: `scripts/fcmap.py`
- Test: `tests/test_fcmap.py` (new)

**Interfaces:**
- Consumes: `prepare()`/`media()` dicts (Task 1), `render.FORMATS`, `render.GRADES` names, `render.transition_of`, `cf.probe`.
- Produces: `fcmap.commands(prep, m, starts, total, fonts: set[str]) -> (steps: list[dict], unmapped: list[str])`. Steps use names: `src<k>` per distinct source file, `seq`, `v<i>` per placed clip (`timeline.place` result; video clip id is `v<i>.clips.0`, its audio `v<i>.clips.1`). This task emits: `file.newProject`, `file.import` per source, `file.newSequence` (format size, `s["fps"]`), per clip `timeline.place` (V1, `seconds`=start, `sourceIn.seconds`=`in`, `duration.seconds`=clip length before speed) + `clip.speedDuration` when `speed != 1` (percent), motion scale for `fit` (crop: fill = `max(W/w, H/h)*100`; pad: fit = `min(...)*100`; blur: two clips, lower on V1 fill + `gaussian_blur` `blurriness` 60, upper on V2 fit), `lumetri` per clip with a `GRADE_LUMETRI` table keyed by every `render.GRADES` name (params from `effects.list`, values the builder picks by comparing one frame against ClipForge's), zoom/punch as motion `scale` keyframes (`time` in ticks, absolute timeline), transitions via `sequence.applyVideoTransition` (`edge: "in"`, frames = duration*fps) with a `TRANSITIONS` table (fade -> `cross_dissolve`, fadeblack -> FilmCraft's dip to black id, others -> nearest by `effects.list kind=VideoTransition`, unknown -> `cross_dissolve` + unmapped note), cards as `file.newColorMatte` (card bg) placed on V1, and `markers.add` per marker (type colour).

- [ ] **Step 1: Failing tests** with a hand-made prep (2 source clips from a 1280x720 fixture, one `speed: 2`, one `zoom: [1.0, 1.2]`, one `fade` transition, a card, `fit: "crop"`, grade `vivid`, 1920x1080):
```python
ids = [st["id"] for st in steps]
assert ids[:3] == ["file.newProject", "file.import", "file.newSequence"]
place = [st for st in steps if st["id"] == "timeline.place"]
assert place[0]["params"]["sourceIn"] == {"seconds": 1} and place[0]["params"]["seconds"] == 0
assert any(st["id"] == "clip.speedDuration" and st["params"]["speed"] == 200 for st in steps)
scale = [st for st in steps if st["id"] == "effects.setParam" and st["params"]["param"] == "scale"]
assert scale[0]["params"]["value"] == 150              # 1280x720 filling 1920x1080
assert any(st["params"].get("keyframe") and st["params"]["value"] == 120 for st in scale)
assert any(st["id"] == "sequence.applyVideoTransition" and st["params"]["effect"] == "cross_dissolve" for st in steps)
assert any(st["id"] == "file.newColorMatte" for st in steps)
assert set(fcmap.GRADE_LUMETRI) >= set(render.GRADES)
```
- [ ] **Step 2:** run -> fails (`No module named 'fcmap'`).
- [ ] **Step 3:** Implement `commands()` for this task's elements (text/audio come in Task 4; return them in `unmapped` until then).
- [ ] **Step 4:** test passes; also run the real steps once through `Session` on the smoke recording and save to a scratch `.fcproj` (`file.saveAs`) to prove FilmCraft accepts every emitted command.
- [ ] **Step 5:** Commit `feat: map ClipForge video, cards and transitions to FilmCraft`.

### Task 4: Map text, captions, audio, logo

**Files:**
- Modify: `scripts/fcmap.py`, `tests/test_fcmap.py`

**Interfaces:**
- Consumes: Task 3 `commands()`; `render.STYLES`, `render.POSITIONS`, profile `colors`/`fonts`/`caption_style`.
- Produces: same `commands()` signature, now also emitting:
  - overlays/callouts (`m["texts"]` minus captions): `graphics.newText` on V3+ at the overlay's start (`time` ticks), `seconds` = its length, `size` = the px `text_filter` would use, profile text colour via `graphics.set`, position converted from `POSITIONS` (x centred: alignment centre at `W/2`; y: the POSITIONS fraction of `H` plus the first-line baseline ≈ `y + size*0.8`), boxed styles (`callout`, `step`, `lower`) get a `graphics.newShape` rectangle layer behind in the box colour.
  - `fonts`: profile font family used when in `fonts` (from `fonts.list`), else `Arial Bold`/`Arial`; each fallback appended to `unmapped` as `title font <family> not installed: used Arial Bold`.
  - captions (`m["subs"]`): `captions.newTrack` (`Subtitle`), `captions.setStyle` (font, size, colour from the caption style), one `captions.add` per cue (`seconds`, `durationSeconds`).
  - audio: game audio level via `clipMixer.set` (volume `level` in dB = `20*log10(source_volume)`) on each `v<i>.clips.1`; narration: `file.import` each line wav, `timeline.place` audio-only (`video: false`) on a new audio track at its start; music `m["bed"]` and each SFX event file likewise on their own tracks, SFX level from `volume`. Ducking is already baked into the bed.
  - logo: `graphics.newFromFile` + motion position/scale/opacity from the profile.
- [ ] **Step 1: Failing tests** extending the Task 3 fixture with a hook overlay, a callout, two caption cues, two narration lines, a bed and one SFX:
```python
txt = [st for st in steps if st["id"] == "graphics.newText"]
assert [t["params"]["text"] for t in txt] == ["WAIT FOR IT...", "KILL"]          # hook uppercased like render
assert txt[0]["params"]["position"][1] < 1080 * 0.2                                # top
assert sum(st["id"] == "captions.add" for st in steps) == 2
assert sum(st["id"] == "timeline.place" and st["params"].get("video") is False for st in steps) == 4  # 2 narr + bed + sfx
steps2, unmapped2 = fcmap.commands(prep, m, starts, total, fonts=set())
assert any("not installed: used Arial Bold" in u for u in unmapped2)
assert not [u for u in unmapped if "not installed" not in u]                       # everything else mapped
```
- [ ] **Step 2:** run -> fails.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** test passes; build the smoke short plan through `Session`, `file.saveAs`, then `filmcraft-cli render --seconds 1 --out f.png` and look at it: hook at the top, caption at the bottom, text readable.
- [ ] **Step 5:** Commit `feat: map text, captions, audio and logo to FilmCraft`.

### Task 5: `build` / `export` commands, settings and the skill flow

**Files:**
- Modify: `scripts/filmcraft.py` (CLI), `scripts/render.py` (`PLAN_KEYS` += `"filmcraft"`), `config.example.json`, `.mcp.json`, `skills/clipforge/SKILL.md` (step 7), `skills/clipforgeslim/SKILL.md` (step 6), `skills/clipforge/references/filmcraft.md`, `skills/clipforge/references/edit-plan-schema.md` (plan key), `README.md` (FilmCraft section)
- Test: `tests/test_filmcraft.py` (integration part)

**Interfaces:**
- Consumes: Tasks 1-4.
- Produces:
  - `PY filmcraft.py build <plan> [--format X] [--force] [--no-open]`: `prepare` -> timeline from `clip_len` -> `media` (work dir as render's) -> `fonts.list` through the session -> `commands` -> `run_steps` -> `file.saveAs` the `.fcproj` (last step) -> print path + unmapped list -> `filmcraft.exe <fcproj>` unless `--no-open`.
  - `PY filmcraft.py export <plan> [--format X]`: prints `exporting <fcproj> (saved <local time>)`, runs `filmcraft-cli run` with `file.open` + `file.exportMedia` (Global Constraints values) to `unique(default_output(...))`, then `render.thumbnail(..., bake_ok=False)` and `write_share` from the plan; warns `chapters and thumbnail follow the plan; the export is <n> s longer/shorter` when lengths differ > 1 s.
  - `filmcraft.editable_for(plan, cfg) -> bool`: plan key wins, else `cfg["filmcraft"]["editable"]`; true but no CLI -> prints `FilmCraft editable mode is on but filmcraft-cli wasn't found: rendering with ClipForge` and returns False.
  - `.mcp.json` `command`: `C:/Program Files/ArtCraft/FilmCraft/filmcraft-cli.exe` (the MSI default the user has); `filmcraft.md` notes the per-user path alternative.
- [ ] **Step 1: Failing test** (skipped with a printed note when no CLI): from the smoke fixtures, `build --no-open` the short plan -> `.fcproj` exists; a second `build` without `--force` after touching the `.fcproj` newer -> exits 1 with the Global Constraints message; `export` -> MP4 exists, `probe` width/height 1080x1920, duration within 1 s of the plan total, `.srt` and `.share.md` exist.
- [ ] **Step 2:** run -> fails.
- [ ] **Step 3:** Implement; then the docs: SKILL.md step 7 gets a branch: "If `PY SCRIPTS/filmcraft.py editable <plan>` prints `yes`" (add that tiny subcommand calling `editable_for`) -> validate with `--voice`, skip the preview, `build`, tell the user "It's open in FilmCraft. Change anything, **save**, then tell me to render the final.", and on that request `export`. Same three lines in `/clipforgeslim` step 6.
- [ ] **Step 4:** all tests: every `tests/test_*.py` and `tests/smoke.py` -> `all checks passed`. Time one `export` of the smoke short plan with the GPU encoder free and note the time in the commit message.
- [ ] **Step 5:** Commit `feat: filmcraft.editable builds an editable FilmCraft project and exports the final`.
