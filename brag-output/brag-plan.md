# ClipForge — brag plan

**What it is:** a Claude Code plugin that turns gameplay and screen recordings into finished, edited videos, rendered locally with ffmpeg.
**For:** people who record hours of gameplay and never edit any of it.
**Sets it apart:** it finds the moments itself (game logs, Steam timeline, hotkeys, OBS chapters, audio peaks, the frames), Claude writes the edit as a JSON plan, and everything renders on your own machine.
**Best claim:** one sentence in, a finished vertical highlight out, with narration, captions, callouts and a .otio timeline.
**Visual hook:** a raw recording's timecode racing upward, then "0 seconds posted."
**Real UI shown:** the `/clipforge` prompt (README copy), the real `analysis.json` markers, the real edit plan, and the **real ClipForge render**: I made a 30s original blocky-game "recording" in the browser, wrote a placeholder game log (Player123, Goblin, Brute), and ran `analyze.py` + `render.py`. Every frame in scene 5 is ClipForge's own output. No real footage or player names.
**Share caption:** see share-copy.txt.

**Angle:** "You recorded it. You'll never edit it. ClipForge will." Tone `default`: punchy and clean. Visual identity: the Minecraft profile's accent `#55FF55` on near-black `#0E110E`, Impact (ClipForge's title font) for headlines, Segoe UI for body text, Cascadia Mono for code.
**Duration:** 45s (the user asked for 30s, then 15s more to show the OBS highlights script).

## Music
Latin Industries (Kevin MacLeod, CC BY 4.0, bundled with ClipForge, mood `hype`), 122 BPM. I start it 0.499s in so beat 1 is frame 0, which makes a bar 1.967s. Every scene cut lands on a bar line. SFX are the bundled CC0 Kenney sounds, kept low under the music. The scene 5 clip brings its own Piper narration and ClipForge SFX, and the music is ducked under it.

## Storyboard (cuts on bar lines)
| # | Time | Scene | On screen | Sound |
|---|---|---|---|---|
| 1 | 0.00–3.93 | Hook | Thumbnails of the recording race past, `2026-12-01 21-00-00.mkv` timecode counts up to 03:12:44. "3 hours of footage." then on bar 2 "0 seconds posted." | music in, low whoosh at bar 2 |
| 2 | 3.93–7.87 | Reveal | Terminal: `/clipforge make a 45s vertical highlight from my last Minecraft session, focus on kills and deaths, hype music, narrator intro` types in. ClipForge wordmark slams in on bar 2 and the line "Turns gameplay into finished, edited videos." | soft key clicks, impact on the wordmark |
| 3 | 7.87–13.77 | Finds the moments | Recording timeline with a playhead. The real markers drop in at 8 / 14 / 20 / 26s: KILL, KILL, DEATH (log + red-tint vision), ACHIEVEMENT Gold Rush. Sources row: game logs · Steam timeline · hotkeys · OBS chapters · audio peaks · frames | ui ticks on each marker |
| 4 | 13.77–19.67 | Writes the edit | The real `highlight.plan.json` types in on the left. On the right, 4 clip cards drop onto an edit track (3.7s · 2.4s · 4.6s · 3.8s). "Claude writes the edit. ffmpeg renders it, on your machine." | whoosh in, ticks |
| 5 | 19.67–25.57 | The result | Phone frame playing the real output (3.2–9.2s of it: KILL callout, "THEN THE BRUTE SHOWED UP", ☠ YOU DIED). File chips pop in: .mp4 .otio .jpg .srt .share.md. "Narration, captions, callouts. Done." | output audio (narration + SFX), music ducked |
| 6 | 25.57–31.48 | It plays along in OBS | Redrawn OBS Scripts window with `clipforge_obs.py`, its real description and settings labels. The checkboxes tick on. Hotkeys card, and "Replay buffer on" lights up | whoosh |
| 7 | 31.48–39.34 | Every moment, its own clip | The game plays at 3.6×. The script log and the recording folder fill with the **real** `scripts/live/engine.py` output for the same log: `Replay 2026-12-05 21-00-11 Minecraft - Kill.mp4`, `...21-00-19 ... - Kill.mp4`, `...21-00-29 ... - Death.mp4` (the advancement is merged into the death clip by the 8s min gap), plus chapters | a ui tick on each save |
| 8 | 39.34–45.00 | Outro | ClipForge wordmark. "A Claude Code plugin · any game · runs locally". Chip: `/plugin install clipforge@clipforge-local`, then "+ the OBS script: obs/clipforge_obs.py" | impact on the wordmark, music fades out over the last 1.6s |
