# Presets

Defined in `scripts/presets.json` (the renderer reads it; edit it there). A plan's `settings` override any key.

| preset | canvas | length | pacing | text | audio | extras |
|---|---|---|---|---|---|---|
| `short-highlight` | 1080x1920 vertical, blurred-fill | ≤ 60 s | fast cuts, 1.12x punch-in on every clip, punch-in on kills | big captions (`text_scale` 1.25), **hook text in the first 2 s** | game 0.8, music 0.35 | auto callouts, auto SFX |
| `showcase` | 1920x1080, letterboxed | any | slow, 1 s crossfades, warm grade | title + end card only | game 0.3, music 0.4, optional calm narration | for builds, prints, models, timelapses |
| `trailer` | 1920x1080, filled | 30-90 s | 0.4 s fade-through-black, cinematic grade | title cards (card clips), feature callouts | narrator, epic music 0.5 | end card with link / IP / Discord, auto SFX |
| `tutorial` | 1920x1080, letterboxed | any | clean cuts, **dead air removed** (cut `silences`) | `step` callouts, auto-captions (`captions: "transcript"`) | mic/narration 1.0, lofi music 0.12 | no grade |
| `montage` | 1920x1080, filled | ≤ 180 s | **cuts snapped to the music beat**, punch-in on kills | auto callouts (KILL, x3 STREAK, ☠) | music 0.6, game 0.45 | built from markers, auto SFX |

## Keys

| key | meaning |
|---|---|
| `width`, `height`, `fps` | output canvas (previews render at 40%) |
| `max_duration` | warns when the plan runs longer |
| `fit` | `crop` (fill, cut edges), `pad` (letterbox), `blur` (fit over a blurred copy, best for 16:9 -> 9:16) |
| `transition` | default transition into each clip: `{"type", "duration"}` |
| `zoom` | default static zoom for clips without `zoom` |
| `color` | default grade: `none`, `vivid`, `warm`, `cool`, `cinematic`, `bw` (a profile's `color_grade` wins over it) |
| `text_scale` | multiplies all text sizes |
| `caption_words` | words per caption chunk (punchy 3-word captions for shorts); 0 = whole sentences |
| `hook_seconds` | warns when there's no `hook` overlay |
| `end_card` | append the profile end card |
| `beat_sync` | shorten each clip so its cut lands on the last beat before its natural end |
| `auto_callouts` | callouts for kill / death / achievement markers inside clips (needs plan `analysis`) |
| `punch_kills` | instant 1.25x zoom at the first kill in clips that set no `zoom` |
| `source_volume`, `music_volume`, `narration_volume` | mix levels. Game audio and music both duck under narration |
| `auto_sfx` | automatic sound effects (plan `sfx` can turn it off or add manual events). On for short-highlight, montage, trailer; off for showcase, tutorial |
| `sfx_volume` | SFX level, default 0.6 |
| `sfx_roles` | optional list limiting the auto roles (`whoosh`, `impact`, `hit`, `sting`, `rise`, `ui`); the cinematic tone uses `["rise", "impact"]` |
| `music_mood` | default music mood (set by tones; replaces the profile's `music_moods` default when the plan's music is `"default"`/unset) |
| `crf` | quality for the final render (lower = better/bigger); NVENC uses it as `-cq` |
| `encoder` | `auto` (default: NVIDIA GPU `h264_nvenc` when it works and no other app is encoding, e.g. Instant Replay; else libx264) or `cpu` (always libx264) |

## Pacing guide (for choosing clips)

- short-highlight: 6-12 clips of 2-6 s. Strongest moment or a hook first. End on a payoff.
- montage: 8-30 clips of 2-5 s, kills/deaths centered on the marker. Let beat sync trim them.
- showcase: 4-10 clips of 5-15 s with slow zoom ramps (`[1.0, 1.1]`). Timelapses at `speed` 4-8.
- trailer: title card -> 3-5 feature beats (clip + callout) -> climax -> end card. Narration over the cards.
- tutorial: chronological, one `step` overlay per step, cut every silence > 1.5 s, keep the mic audio.
