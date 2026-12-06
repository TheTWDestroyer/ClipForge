# OBS Highlights Plugin Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Invoke the `ponytail:ponytail` skill before writing any code and follow it.

**Goal:** An OBS script that does for OBS what NVIDIA Highlights and Steam Game Recording do: it keeps a replay buffer running while you play, detects moments (kills, deaths, advancements, your hotkeys), saves a named clip for each one, and marks it on the full recording's timeline. ClipForge then reads those markers with no extra steps.

**Architecture:** A thin OBS Python script (`obs/clipforge_obs.py`), loaded in OBS via Tools > Scripts, glues OBS to a pure-Python engine (`scripts/live/`). The engine has no OBS imports, so it can be tested. It tails game logs with the existing Minecraft parser, debounces events, and decides when to save. Events go to the existing `~/.clipforge/markers.jsonl` (with types now), so ClipForge's `hotkey_log` marker source picks them up for both full recordings and saved clips.

**Tech Stack:** OBS Studio 30.2+ (chapter markers in Hybrid MP4), OBS Python scripting (`obspython`, needs the Python path set in Tools > Scripts > Python Settings), Python 3 stdlib, existing `scripts/markers/minecraft_log.py`.

**Spec:** the user's request of 2026-12-05: "an OBS plugin to do what NVIDIA recording highlight and Steam video recording highlight do". The feature parity targets are in the table below.

| NVIDIA / Steam feature | This plugin |
|---|---|
| Always-on instant replay (NVIDIA) / background recording (Steam) | Starts OBS's replay buffer when a game capture hooks a game; optionally stops it on unhook |
| Auto-saved highlight clips on game events (NVIDIA Highlights) | Saves the replay buffer a few seconds after a detected event; the file is named `<Game> <date> <time> - <Event>.mp4` |
| Timeline markers on the recording (Steam timeline, Ctrl+F12) | OBS chapter marker (Hybrid MP4) plus a typed entry in `markers.jsonl` |
| Manual marker hotkey | OBS hotkeys "ClipForge: mark moment" and "ClipForge: save highlight", set in OBS Settings > Hotkeys |
| Game events from the game itself | v1: game log tailing (Minecraft, plus any profile `log_regex`). Other games: hotkeys. Audio and visual detection are out of scope for v1 (see the end) |

## Global Constraints

- No compiled plugin. A single OBS script file plus a pure-Python engine. Stdlib only; no pip installs inside OBS's Python.
- The OBS minimum is 30.2. The script must disable features the running OBS lacks, with a log line, never crash. For example, if the chapter API is missing, keep the `markers.jsonl` entry only.
- Never delete or overwrite recordings. Rename a saved replay only if the target name doesn't exist (otherwise append ` (2)`).
- `markers.jsonl` stays backward compatible. Old lines `{"t", "type": "manual", "label"}` keep working, and new optional keys are `confidence`, `priority`, `source`, `game`.
- Everything is read from the existing `config.json` (`markers.hotkey_log.file`, `markers.minecraft_log`, `player_name`) plus a new `live` section:
```json
"live": { "auto_replay_buffer": true, "stop_on_unhook": false, "save_types": ["kill", "death", "achievement", "manual"],
          "post_roll": 3, "min_gap": 8, "poll_ms": 500 }
```
- Commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **Several events in a burst** (a triple kill in 4 s) → one saved clip covering all of them, not three overlapping saves. Every event still gets its own marker. (Task 3 test: `min_gap`.)
2. **The replay buffer is not running when an event fires** (the user stopped it, or there's no game capture) → a marker is still written. The save is skipped with one log line and no exception. (Task 4 manual check, Task 3 test of the decision.)
3. **The Minecraft log rotates mid-session** (game restart truncates `latest.log`) → the tailer detects truncation/inode change and continues from the start of the new file, without replaying old lines. (Task 2 test.)
4. **OBS script reload / OBS restart while a game is running** → no duplicate markers for log lines from before the script loaded: the tailer starts at end-of-file. (Task 2 test.)
5. **A saved replay clip analyzed by ClipForge** → its markers align. This needs the replay-file start-time fix in Task 1: OBS names replays by save time, not start time. (Task 1 test.)

---

### Task 1: ClipForge reads typed live markers, and replay clips align

**Files:**
- Modify: `scripts/markers/hotkey_log.py` (`collect`), `scripts/sources/obs.py` (`scan`: replay start time), `skills/clipforge/references/marker-schema.md`, `skills/clipforge/references/sources.md`
- Test: `tests/test_markers.py` (extend)

**Interfaces:**
- Produces: the `markers.jsonl` line format, consumed by Tasks 3 and 4:
  `{"t": epoch_float, "type": TYPES member, "label": str, "source": "obs_live:<detector>", "confidence": float, "priority": 1-3, "game": str}`.
  Every key except `t` is optional. `type` defaults to `"manual"`, `confidence` to `1.0`, `priority` to `3` if manual else `2`.

- [ ] **Step 1: Write failing tests.**
  - A jsonl with one old-style line and one `{"t":…, "type":"kill", "label":"killed Steve", "source":"obs_live:minecraft", "confidence":0.95, "priority":2}`. `collect` returns `manual/1.0/3` and `kill/0.95/2`, with `source` `"hotkey_log"` and `"obs_live:minecraft"` respectively.
  - An OBS file `Replay 2026-12-01 21-00-30.mp4` of 30 s duration (make it with ffmpeg `testsrc`, as `smoke.py` does) has `start` == local epoch of `2026-12-01 21:00:00`.
- [ ] **Step 2: Run** `py -3 tests/test_markers.py`. Expected: FAIL on both.
- [ ] **Step 3: Implement.**
  - In `collect`, read the optional keys with those defaults, and drop unknown types to `"custom"`.
  - In `obs.scan`: when the stem starts with `Replay` (OBS's default replay prefix; also make it configurable as `sources.obs.replay_prefix`), set `start = name_time - probe(f)["duration"]`, and set duration from the probe.
- [ ] **Step 4: Run** the markers test and `tests/smoke.py`. Expected: pass.
- [ ] **Step 5: Commit** `fix: replay clip start time; typed hotkey_log markers`.

### Task 2: Log tailer

**Files:**
- Create: `scripts/live/__init__.py` (empty), `scripts/live/tail.py`
- Test: `tests/test_live.py`

**Interfaces:**
- Produces: `class LogTail(path: Path)` with:
  - `poll() -> list[str]`: new complete lines since the last poll.
  - The first poll starts at end-of-file.
  - If the file shrinks or its `st_ino`/`st_ctime` changes, the tail restarts from offset 0 of the new file.
  - A partial last line is held until it is complete.
  - A missing file returns `[]` and the tail starts once the file appears.
  - Read bytes and decode as UTF-8 with `errors="replace"`.

- [ ] **Step 1: Write failing tests** in a temp dir:
  - Existing content is not returned. Lines appended after the first poll are.
  - A half-written line is returned only after its `\n`.
  - Truncating and rewriting the file returns only the new lines.
  - A missing file followed by its creation returns lines after creation.
- [ ] **Step 2: Run** `py -3 tests/test_live.py`. Expected: FAIL (no module).
- [ ] **Step 3: Implement `LogTail`.**
- [ ] **Step 4: Run.** Expected: `live: all checks passed`.
- [ ] **Step 5: Commit** `feat: live log tailer`.

### Task 3: Live event engine

**Files:**
- Create: `scripts/live/engine.py`
- Test: `tests/test_live.py` (extend)

**Interfaces:**
- Consumes: `LogTail` (Task 2); `minecraft_log.LINE_RE`, `minecraft_log.classify(text, player, rules, include_chat)`; `cf.load_config`, `cf.load_profile`, `cf.profile_for`, `cf.globbed`; the jsonl format (Task 1).
- Produces:
  - `class Engine(cfg: dict, game: str = "", now=time.time)`
  - `Engine.set_game(game: str) -> None`: chooses the profile via `profile_for(game, cfg)` and log rules from it. Log tailing is enabled when `"minecraft_log"` is in the profile's `marker_sources`.
  - `Engine.tick() -> list[Action]`: polls the tailers and returns actions due now.
  - `Engine.mark(type: str, label: str, source: str) -> list[Action]`: used by the hotkeys.
  - `Action = dict`, one of:
    - `{"do": "marker", "event": {...jsonl dict...}}`
    - `{"do": "chapter", "name": "Kill: killed Steve"}`
    - `{"do": "save", "label": "Kill", "events": [...]}`
  - Writes each event line to `markers.jsonl` itself (append, one `json.dumps` per line, flushed).
- Save rule: an event whose type is in `live.save_types` schedules a save at `event_time + post_roll`. Another qualifying event before the save fires pushes the save to `latest_event + post_roll`, and the save covers all of them. The save label is the highest-priority event type, e.g. "Kill x3" when the save covers several kills. After a save, events within `min_gap` seconds attach to no new save unless they come after `last_save + min_gap`.
- Which log files to tail: the newest `latest.log` among `globbed(markers.minecraft_log.log_dirs)` (re-checked every 30 s, so switching between the vanilla and CurseForge launchers works).

- [ ] **Step 1: Write failing tests** with a fake clock and a temp `latest.log`, and the config pointing at temp dirs:
  - Appending `[21:00:20] [Render thread/INFO]: [System] [CHAT] Steve was slain by Player123` gives a marker action (type kill) and a chapter action on the next `tick()`. No save happens before `now + post_roll`, and one save happens after.
  - Three kills at t, t+2, t+4 → three marker actions and exactly one save, labelled `Kill x3`, at t+4+post_roll.
  - A `chat` event (include_chat true) is in no save, because it isn't in `save_types`.
  - `mark("manual", "clutch", "obs_live:hotkey")` → marker + chapter + save.
  - `set_game("Rust")` → no log tailing (the default profile has no `minecraft_log`), and hotkeys still work.
  - The `markers.jsonl` contents after the test are parseable by `hotkey_log.collect` (round trip through Task 1).
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement `Engine`.** The log line time comes from the `[HH:MM:SS]` stamp on today's date. If the stamp is more than 5 s from `now`, use `now`: the line was just written, and that keeps alignment exact without date math.
- [ ] **Step 4: Run** `tests/test_live.py` and `tests/test_markers.py`. Expected: pass.
- [ ] **Step 5: Commit** `feat: live highlight engine`.

### Task 4: OBS script

**Files:**
- Create: `obs/clipforge_obs.py`, `obs/README.md`
- Modify: `config.example.json` (the `live` section from Global Constraints), `README.md` (an "OBS highlights" section), `scripts/setup_check.py` (optional check: OBS ≥ 30.2 found via `obs64.exe` file version on Windows; otherwise skip)

**Interfaces:**
- Consumes: `Engine` (Task 3). It is imported by putting `<repo>/scripts` on `sys.path`, with the repo path taken from the script file's own location.
- OBS APIs used. Verify each exists in `obspython` on the installed OBS in Step 1:
  - `script_description`, `script_load`, `script_unload`, `script_properties`, `script_update`
  - `timer_add(cb, ms)`, `timer_remove`
  - `obs_hotkey_register_frontend(name, desc, cb)` with `obs_hotkey_save` / `obs_hotkey_load` and `obs_data_get_array`, so the bindings persist
  - `obs_frontend_replay_buffer_active`, `obs_frontend_replay_buffer_start`, `obs_frontend_replay_buffer_stop`, `obs_frontend_replay_buffer_save`, `obs_frontend_get_last_replay`
  - `obs_frontend_add_event_callback` (`OBS_FRONTEND_EVENT_REPLAY_BUFFER_SAVED`)
  - `obs_frontend_recording_active`, `obs_frontend_recording_add_chapter(name)` (30.2+)
  - game capture hook signals: `signal_handler_connect(obs_source_get_signal_handler(src), "hooked" / "unhooked", cb)`, with calldata strings `executable` and `title`

- [ ] **Step 1: Run a feasibility spike** on the user's OBS.
  - Write a 20-line throwaway script that logs `hasattr(obspython, name)` for every API above and connects the `hooked` signal on the first game capture source.
  - Load it in OBS (Tools > Scripts; set the Python path to the user's Python 3.12 install first) and read the script log.
  - Record the OBS version, the Python version OBS accepted, and any missing API in `obs/README.md`.
  - If `obs_frontend_recording_add_chapter` is missing from `obspython`, the chapter action becomes a no-op with a log line.
  - If `hooked` signals are unavailable, the game name comes from the script setting "Game" (default: blank → default profile).
- [ ] **Step 2: Implement `clipforge_obs.py`.**
  - `script_load`:
    - Load the config and build the `Engine`.
    - Register the two hotkeys.
    - Add a frontend event callback.
    - Connect hook signals on every `game_capture` source, re-scanned on `OBS_FRONTEND_EVENT_SCENE_CHANGED`.
    - Start `timer_add(tick, live.poll_ms)`.
  - On hook: `engine.set_game(title or exe stem)`. If `auto_replay_buffer` is on and the buffer is inactive, start it.
  - On unhook with `stop_on_unhook`: stop it.
  - `tick`: run `engine.tick()` and execute each action.
    - `marker`: nothing more (the engine already wrote it).
    - `chapter`: only if recording is active.
    - `save`: if the replay buffer is active, remember `pending_label` and call `obs_frontend_replay_buffer_save()`. Otherwise log `"replay buffer off: marker kept, no clip saved"`.
  - On `REPLAY_BUFFER_SAVED`: rename `obs_frontend_get_last_replay()` to `<same folder>/<Game> <YYYY-MM-DD HH-MM-SS> - <pending_label><ext>`.
    - Keep OBS's timestamp, i.e. the save time. Task 1 computes the start from it, using the `Replay` prefix, so use a name that still starts with the configured `replay_prefix`: `Replay <date time> <Game> - <label>.mp4`.
    - Retry the rename for up to 2 s if the file is still locked.
  - Properties shown in the OBS script UI: auto replay buffer, stop on unhook, post-roll, min gap, save types (checkboxes), game override. `script_update` writes them back into `engine.cfg["live"]`, in memory only; config.json is never written from OBS.
  - Wrap every callback in `try/except` and print a one-line error to the script log. An exception inside an OBS callback must never propagate.
- [ ] **Step 3: Manual verification in OBS.** There's no automated harness for obspython. Record each result in `obs/README.md`.
  1. Load the script with a Game Capture on Minecraft. The replay buffer starts by itself.
  2. Die in game. After about 3 s a file `Replay … Minecraft - Death.mp4` appears in the recording folder.
  3. Kill 3 mobs? Mob kills aren't logged, so use the hotkey 3 times within 4 s: one clip, `Manual x3`.
  4. While recording (Hybrid MP4), die once. Then `ffprobe -show_chapters` lists a "Death: …" chapter at the right time (±1 s).
  5. Run `py -3 scripts/analyze.py "<saved replay>" --no-frames`. The death marker is at clip time ≈ `duration - post_roll` (±1 s).
  6. Reload the script mid-game. No duplicate markers appear in `markers.jsonl`.
  7. Stop the replay buffer and die. A marker line is written, the log says no clip was saved, and nothing crashes.
- [ ] **Step 4: Write docs.**
  - `obs/README.md`: install (Tools > Scripts > Python Settings > your Python folder; + add `obs/clipforge_obs.py`), the hotkeys, the settings, what works per game, and the verification table.
  - README section and `marker-schema.md` row (`obs_live:*` sources arrive via `hotkey_log`).
- [ ] **Step 5: Commit** `feat: OBS highlights script`.

### Out of scope for v1 (list in obs/README.md as "planned")

- **Audio-spike detection** (loud moments in any game). It needs an `obs_volmeter` callback from Python, which is unreliable under the GIL; it would be done as a C plugin or by polling a recording.
- **Visual detection** (kill-feed / "YOU DIED" banners in other games). The existing `vision_detect` module runs after recording; running it live needs frame access that OBS scripts don't have cheaply.
- **Reading Steam timeline game events live.** Steam writes them only when the game session ends.
- **A compiled C++ plugin with its own dock UI.** Only worth it if the script approach hits the limits above.
