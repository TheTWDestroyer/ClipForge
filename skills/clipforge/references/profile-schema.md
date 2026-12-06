# Profile schema (`profiles/<name>.json`)

A profile holds a game's or project's branding and marker rules. **To add a game, copy `default.json` to
`profiles/<game>.json` and edit it** (Claude does this itself for a game with no profile). No code changes.
`analyze.py` picks the profile whose `game_match` is in the recording's game name; `--profile <game>` forces one.

| key | example | meaning |
|---|---|---|
| `name` | `"minecraft"` | display name |
| `game_match` | `"minecraft"` | matches recordings' game names (Steam app name, NVIDIA folder) for "my last session" |
| `footage_sources` | `["obs", "steam", "nvidia"]` | where to look for this game's footage |
| `logo` | `"assets/logo.png"` | PNG watermark, relative to `profiles/`. Empty = none |
| `logo_position` | `"top-right"` | `top-right`, `top-left`, `bottom-right`, `bottom-left` |
| `logo_scale`, `logo_opacity` | `0.12`, `0.85` | width as a fraction of the canvas; alpha |
| `colors` | `{"text", "outline", "accent", "card_bg"}` | hex colors. `accent` fills callout/step boxes, `card_bg` is title/end cards |
| `fonts` | `{"title", "body", "symbol"}` | Each value is a role (`title`, `body`, `symbol`), a family name (`"Impact"`) or a .ttf/.otf path (relative paths are from `profiles/`, e.g. `assets/fonts/Oswald.ttf`; a missing file falls back to Arial Bold). Roles fall back per OS: Windows Impact / Arial Bold / Segoe UI Symbol, macOS Impact / Arial Bold / Apple Symbols, Linux DejaVu Sans. `symbol` must contain ☠ etc. `setup_check` reports a font it can't find |
| `caption_style` | `{"case": "upper", "outline": 4}` | caption/hook casing (`case`: `upper`, `lower`, `none`; `uppercase: true` still works) and outline thickness. A tone's `caption_style` merges into it |
| `color_grade` | `"vivid"` | overrides the preset grade |
| `music_moods` | `{"montage": "hype", ...}` | default mood per preset |
| `voice` | `{"engine": "piper", "piper_voice": "en_US-ryan-high", "edge_voice": "en-US-GuyNeural", "speed": 1.0}` | narration defaults. Piper voices: download with `py -3 -m piper_tts.download_voices --download-dir %USERPROFILE%\.clipforge\voices <name>`; edge voices: `py -3 -m edge_tts --list-voices` |
| `narrator` | `"Friendly Minecraft YouTuber: hype on kills..."` | persona for the narration script Claude writes (tone, vocabulary). The user's request overrides it |
| `end_card` | `{"lines": ["Play X", "IP: ...", "discord.gg/..."], "duration": 4}` | first line big, the rest below |
| `callouts` | `["CLUTCH!", ...]` | vocabulary to pick from for hand-placed callouts |
| `marker_callouts` | `{"kill": "KILL", "death": "☠ YOU DIED", "achievement": "...", "streak": "x{n} STREAK"}` | auto-callout texts. `streak` is used for kills ≤ 10 s apart |
| `marker_sources` | `["minecraft_log", "hotkey_log", "obs_chapters", "steam_timeline", "overlap"]` | which marker modules run (add `vision_detect` to enable the visual fallback) |
| `marker_rules.rolls` | `{"kill": [4, 2]}` | seconds before / after each marker type when building candidate clips |
| `marker_rules.log_regex` | see below | extra log rules (server messages) for `minecraft_log` |
| `marker_rules.vision_cues` | see marker-schema.md | visual cues for `vision_detect` |
| `brands` | `{"EtherealMC": {...}}` | sub-brands: any keys above, deep-merged over the profile when `brand` is set |

## Custom log rules

```json
"log_regex": [
  { "pattern": "^\\[EtherealMC\\] {player} has slain (\\w+)", "type": "kill", "label": "killed {1}", "priority": 2 }
]
```
`pattern` is a Python regex matched against the chat text (after `[CHAT]`, colour codes removed). `{player}` is
replaced by your name. `label` can use `{0}` (whole match) and `{1}`... (groups). The first matching rule wins and
runs before the vanilla rules. Optional: `confidence` (default 0.9), `priority` 1-3 (default 2).

The shipped EtherealMC / SkyDreamsMC rules are **examples**: replace them with lines copied from your real
`latest.log`, and replace the IP, Discord and logo placeholders. Logos go in `profiles/assets/`.
