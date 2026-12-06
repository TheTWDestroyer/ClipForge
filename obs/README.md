# ClipForge highlights for OBS

An OBS script that keeps the replay buffer running while you play, saves a named clip a few seconds after each
detected moment (kill, death, advancement, your hotkey), and marks the moment on the full recording. ClipForge reads
those markers with no extra steps.

## Install

1. OBS 30.2 or newer (chapter markers need it).
2. Tools > Scripts > Python Settings: pick the folder of your Python 3.12 install, e.g.
   `%LOCALAPPDATA%\Programs\Python\Python312`.
3. Scripts tab: `+`, then pick `obs/clipforge_obs.py` from this repo.
4. Keep the ClipForge folder where it is; the script finds `scripts/` from its own location.

## Hotkeys

Set them in OBS Settings > Hotkeys:

- **ClipForge: mark moment**: marker + chapter only.
- **ClipForge: save highlight**: marker + chapter + a saved clip.

## Script settings

- Start replay buffer when a game is captured
- Stop replay buffer when the game closes
- Seconds after the event to save (post-roll)
- Min seconds between saved clips
- Save a clip on: kill, death, achievement, manual, chat, custom
- Game (blank = taken from the game capture)

Defaults come from the `live` section of `config.json`. Changes made in OBS stay in memory; `config.json` is never
written from OBS.

## Clip names

`Replay <save time> <Game> - <Event>.mp4`, e.g. `Replay 2026-12-05 21-00-30 Minecraft - Death.mp4`. Several events
in a burst give one clip, e.g. `Kill x3`. A name that already exists gets ` (2)`; nothing is overwritten.

The `Replay` prefix stays on purpose: OBS names replays by save time, and ClipForge uses that prefix
(`sources.obs.replay_prefix`) to set the clip start = name time - clip length.

## Markers

Every event is appended to `~/.clipforge/markers.jsonl` (`markers.hotkey_log.file`). ClipForge's `hotkey_log` source
reads it for both full recordings and saved clips. While recording as Hybrid MP4, each event is also an OBS chapter.
If the replay buffer is off, the marker is still written and the log says no clip was saved.

## What works per game

- **Minecraft**: kills, deaths and advancements from `latest.log`.
- **Other games**: the two hotkeys.

## Recording format

Chapters need Hybrid MP4: Settings > Output > Recording format.

## Verification

Manual checks (no automated harness for `obspython`).

| # | Check | Result |
|---|---|---|
| 1 | Load the script with a Game Capture on Minecraft; the replay buffer starts by itself | not yet run |
| 2 | Die in game; after about 3 s `Replay ... Minecraft - Death.mp4` appears in the recording folder | not yet run |
| 3 | Press "save highlight" 3 times within 4 s; one clip, `Manual x3` | not yet run |
| 4 | Record (Hybrid MP4) and die once; `ffprobe -show_chapters` lists a "Death: ..." chapter at the right time (+-1 s) | not yet run |
| 5 | `py -3 scripts/analyze.py "<saved replay>" --no-frames`; the death marker is at clip time about `duration - post_roll` (+-1 s) | not yet run |
| 6 | Reload the script mid-game; no duplicate markers in `markers.jsonl` | not yet run |
| 7 | Stop the replay buffer and die; a marker line is written, the log says no clip was saved, nothing crashes | not yet run |

Tested environment: OBS 32.1.2, Python 3.12.10 (Windows 11); feasibility spike not yet run in OBS.

## Planned

- Audio-spike detection (loud moments in any game). Needs an `obs_volmeter` callback from Python, which is unreliable
  under the GIL; likely a C plugin or polling a recording.
- Visual detection (kill feed, "YOU DIED" banners in other games). `vision_detect` runs after recording; live use needs
  frame access OBS scripts don't have cheaply.
- Reading Steam timeline game events live. Steam writes them only when the game session ends.
- A compiled C++ plugin with its own dock UI, only if the script approach hits these limits.
