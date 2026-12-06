# ClipForge

A Claude Code plugin that turns gameplay and screen recordings into finished, edited videos. Everything runs
locally with ffmpeg; the only optional online step is edge-tts narration.

```
/clipforge make a 45s vertical highlight from my last Minecraft session, focus on kills and deaths, hype music, narrator intro
/clipforge 3 minute Rust raid recap for YouTube in 4K, funny narration
/clipforge turn my last Destiny 2 clip into a YouTube video and a TikTok
/clipforgeslim 5 minute montage from my last session, only kills   # same output, fewer tokens
```

## Examples

[![Watch the 45 s ClipForge launch video](docs/media/clipforge-launch.jpg)](docs/media/clipforge-launch.mp4)

**[Watch the launch video (45 s, sound on)](docs/media/clipforge-launch.mp4)**: from a raw recording to a finished short, plus the OBS script that clips while you play. Music: Latin Industries by Kevin MacLeod (incompetech.com), CC BY 4.0.

| A `short-highlight` ClipForge rendered | The OBS highlights script |
|---|---|
| <img src="docs/media/short-highlight.gif" width="200" alt="Vertical highlight with a Wait for it hook, KILL and x2 STREAK callouts and narrated captions"> | <img src="docs/media/obs-highlights.gif" width="480" alt="Gameplay at 3.6x speed while named replay clips appear in the recording folder after each kill and death"> |
| Two kills, a death and an advancement, all found from the game log and the frames. Hype tone, Piper narration, captions on. | While you play: a named replay after each kill, death or advancement, plus a chapter on the recording. |

All of these use synthetic footage of an original blocky game; how they were made is in [docs/media/README.md](docs/media/README.md).

Works with any game. Minecraft gets extra markers from its logs; every game gets hotkey markers, Steam timeline events,
NVIDIA/Steam saved clips, OBS chapters, audio peaks and what Claude sees in the frames.

Claude finds the footage (OBS, Steam Game Recording, NVIDIA app, any file), collects moments (Minecraft logs, Steam
timeline markers, your hotkey markers, OBS chapters, saved clips, audio peaks, optional visual cues), looks at
sampled frames, writes an **edit plan** (JSON), renders a low-res preview, then the final MP4. A `.otio` timeline
for FilmCraft or any other editor is written next to it, with a thumbnail `.jpg`, a `.share.md` (titles, description, chapters, hashtags) and an `.srt` when captions are burned.

## Pipeline

```
sources  ->  markers  ->  analysis  ->  edit_plan.json  ->  render.py  ->  MP4 (+ .otio)
footage.py   markers/     analyze.py    (Claude writes)      ffmpeg
```

| script | job |
|---|---|
| `scripts/setup_check.py` | checks dependencies and folders, prints install commands; `--write-config` auto-detects paths |
| `scripts/footage.py` | `list` / `latest` / `prepare` footage from every source (stitches Steam recordings) |
| `scripts/analyze.py` | markers, audio peaks, silences, scene cuts, frame samples + contact sheets, transcript -> analysis.json |
| `scripts/render.py` | validates and renders an edit plan (`--preview`, `--validate`) |
| `scripts/tts.py` | narration: Piper (offline, default) or edge-tts |
| `scripts/music.py` | picks/loops/fades/ducks music by mood; beat detection for montages |
| `scripts/markers/hotkey_log.py` | run while playing: F9 = marker, F10 = marker + tag |
| `scripts/start_filmcraft.ps1` | starts FilmCraft with its control port for the MCP bridge |

## Setup

Run one command from the ClipForge folder. It installs Python 3.9+, ffmpeg, the optional Python packages
(`requirements.txt`), the Piper voice, and writes your `config.json`. Safe to re-run; it prints `[ok]` / `[skip]` / `[warn]`.

- Windows: `powershell -ExecutionPolicy Bypass -File install.ps1`
- macOS / Linux: `sh install.sh` (on Linux with an externally-managed Python it falls back to a venv in `~/.clipforge/venv`)

Then install the plugin in Claude Code:
```
/plugin marketplace add TheTWDestroyer/ClipForge
/plugin install clipforge@clipforge
```
(To use your local copy instead, pass its folder path to `/plugin marketplace add`.)

`install.sh` and macOS/Linux support have not been tested on real macOS/Linux machines yet.

### Manual setup

1. **Python 3.9+**: `py -3 --version` (install: `winget install -e --id Python.Python.3.12`). macOS/Linux: `python3 --version`.
2. **ffmpeg** (full build):
   `winget install -e --id Gyan.FFmpeg`. Open a new terminal / restart Claude Code afterwards so PATH updates.
   macOS: `brew install ffmpeg`. Debian/Ubuntu: `sudo apt install ffmpeg`.
3. **Python packages**:
   ```
   py -3 -m pip install --user -r requirements.txt
   ```
   (macOS/Linux: `python3 -m pip install --user -r requirements.txt`)
4. **A Piper voice** (offline narration, about 120 MB):
   ```
   py -3 -m piper_tts.download_voices --download-dir "%USERPROFILE%\.clipforge\voices" en_US-ryan-high
   ```
   (macOS/Linux: `python3 -m piper_tts.download_voices --download-dir ~/.clipforge/voices en_US-ryan-high`)
5. **Plugin**: the two `/plugin` commands above.
6. **Config**: `py -3 scripts\setup_check.py --write-config` (or `python3 scripts/setup_check.py --write-config`) creates your `config.json` from `config.example.json`
   and fills in what it detects (OBS, Steam, NVIDIA folders, Minecraft log folders, player name). Check it. It holds
   local paths, so it is git-ignored and never committed. `/clipforge` runs this check on first use too.
7. **Music**: add royalty-free tracks to `music/<mood>/` (see `music/README.md`). 10 CC BY 4.0 tracks are bundled
   (`assets/music/CREDITS.md`); your own `music/<mood>/` tracks win, and the credit line lands in the share file automatically.
   Whooshes, impacts and stings are added automatically from bundled CC0 sound effects (`assets/sfx/CREDITS.md`).
8. **Branding**: replace the placeholder IP / Discord / logo in `profiles/minecraft.json` (EtherealMC, SkyDreamsMC)
   and put logos in `profiles/assets/`. Copy a real kill/event line from your server's `latest.log` into
   `marker_rules.log_regex` (see the schema).

Run `py -3 scripts\setup_check.py` any time. It exits non-zero only when something required is missing.

## Recording tips (better markers)

- **Hotkey markers**: run `py -3 scripts\markers\hotkey_log.py` before playing. F9 drops a marker, F10 asks for a
  tag. Keys are set in `config.json`. Pick keys OBS/NVIDIA don't already use.
- **OBS**: record as *Hybrid MP4* and bind "Add Chapter Marker" for chapters ClipForge reads. Keep the default
  filename format (or set `filename_format`).
- **OBS highlights script**: see below.
- **Steam**: Ctrl+F12 adds a timeline marker. Timeline-enabled games add kills/deaths themselves. Steam writes the
  timeline JSON when the game session ends.
- **NVIDIA**: Highlights named `... - Death.mp4` become death markers on overlapping recordings.
- **Minecraft**: works from the normal client log; nothing to install. Keep the game and recording PC clocks the same
  (they are, on one PC).

## OBS highlights

An OBS script (OBS 30.2+) that keeps the replay buffer on while you play, saves a named clip after kills, deaths,
advancements and your hotkey, and marks the recording. ClipForge reads its markers automatically. Install: in OBS,
Tools > Scripts > Python Settings, pick your Python 3.12 folder; then `+` and choose `obs/clipforge_obs.py`.
Details, hotkeys and settings: `obs/README.md`.

## Presets and export sizes

`short-highlight` (9:16, ≤60 s), `showcase`, `trailer`, `tutorial`, `montage` (beat-synced). Details:
`skills/clipforge/references/presets.md`.

Any edit can be exported as `youtube` (1920x1080), `2k` (2560x1440), `4k` (3840x2160) or `shorts` / `reels` / `tiktok`
(1080x1920): ask for it, or `py -3 scripts\render.py plan.json --format 4k`. Text and effects scale to the size. A
landscape edit exported vertical fills the frame with a blurred copy behind it. A 1080p recording exported in 4K is
upscaled (YouTube streams 4K uploads at a higher bitrate, so it can still look better there).

## Narration

Claude writes the voice-over script itself from the markers, frames and transcript, in the profile's `narrator`
persona (or the tone you ask for), and shows it to you before the final render. `render.py --validate --voice` speaks
it offline with Piper and checks every line fits its slot. Say "no narration" to skip it, or set
`defaults.narration: false` in `config.json`.

## Accessibility

Captions are on by default: the narration lines, or your mic transcript when there is no narration. Ask for
"accessible captions" (plan `caption_style: "accessible"`, or `defaults.caption_style` in `config.json`) for larger
yellow text on a black box, max 2 lines. Say "no captions" (plan `captions: "none"`) to turn them off.

## Adding a game

Nothing to do: ask for any game and Claude creates `profiles/<game>.json` from `default.json` (callout words,
narrator tone, music moods). `analyze.py` then picks it automatically from Steam/NVIDIA game names. To customize, edit
that file: `game_match`, colors, fonts, logo, end card, `marker_sources`, optional `vision_cues`. No code changes. Schema: `skills/clipforge/references/profile-schema.md`.

## Trending lookup (optional)

Ask for "make it like what's trending" and ClipForge checks what is popular on YouTube Gaming, then suggests length,
Short vs long, hook text and titles. Trends are a guide, not a guarantee of views. It needs a free YouTube Data API
key: create a project at https://console.cloud.google.com, enable "YouTube Data API v3", add an API key under
Credentials, and set `YOUTUBE_API_KEY` (or `youtube.api_key` in `config.json`). Details and quota:
`skills/clipforge/references/trending.md`.

## FilmCraft (optional)

Install FilmCraft (MSI from https://github.com/storytold/filmcraft/releases), then run
`powershell -File scripts\start_filmcraft.ps1`. The first run creates `FILMCRAFT_CONTROL_TOKEN`, so restart Claude Code
once. `.mcp.json` runs `filmcraft-cli mcp --bridge 127.0.0.1:9886`. Port 9886 is FilmCraft's documented port; 9876
is the Blender MCP default. FilmCraft's docs mark bridge mode deprecated: if it disappears, switch `.mcp.json` `args`
to `["mcp"]` and enable Settings > AI agents. After a render, `/clipforge` offers to import the `.otio` timeline,
markers included. Details: `skills/clipforge/references/filmcraft.md`.

**Editable mode:** set `"filmcraft": {"editable": true}` in `config.json` and ClipForge builds the whole edit (clips,
text, captions, colour, zooms, transitions, narration, music, SFX, logo) as an editable FilmCraft project instead of
rendering it. Change anything in FilmCraft, save, then tell Claude "render the final": FilmCraft exports the MP4 and
ClipForge adds the thumbnail and share text. No control token or bridge is needed for this.

## Tests

```
py -3 tests\test_markers.py   # log parsing, midnight rollover, merge, NVIDIA names, Steam protobuf
py -3 tests\smoke.py          # synthetic recording -> analyze -> preview -> beat-synced montage + OTIO (~15 s)
```

## Known limits

- The Steam recording format is undocumented. It was reverse-engineered from a real folder in Dec 2026 and can break
  with a Steam update. Fallback: export the clip from Steam and use the MP4.
- Steam game-event field names (beyond `usermarker`) are read defensively; no sample with game events was
  available.
- NVIDIA Highlights store no exact event time: the event marker is placed at 75% of the clip.
- Vision cues are heuristics (confidence ≤ 0.5); tune them on real footage.
- Zoom ramps use `zoompan`, which can shimmer slightly on very slow ramps.
- `config.json` lives in the plugin folder (git-ignored). Set `CLIPFORGE_CONFIG` to keep it elsewhere across plugin updates.
