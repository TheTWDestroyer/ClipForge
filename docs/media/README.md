# README media

Everything here comes from synthetic footage: a 30 s clip of an original blocky game drawn in a browser, plus a hand-written
`latest.log` with placeholder names (Player123, Goblin, Brute). No real recordings, chat or usernames.

- `short-highlight.gif`: real ClipForge output. `analyze.py --profile <minecraft profile + vision_detect>` found
  2 kills, the death (log + red-tint vision cue) and the advancement. Then `render.py` rendered this plan:

  ```json
  {
    "source": "rec/2026-12-01 21-00-00.mkv", "preset": "short-highlight", "tone": "hype",
    "analysis": "rec/output/2026-12-01 21-00-00.analysis/analysis.json",
    "settings": {"fit": "crop"}, "music": false,
    "clips": [{"in": 5.5, "out": 9.2}, {"in": 12.6, "out": 15.0}, {"in": 18.2, "out": 22.8}, {"in": 25.0, "out": 28.8}],
    "overlays": [{"text": "Wait for it...", "style": "hook", "start": 0, "end": 2}],
    "narration": [{"text": "Two goblins. Six seconds.", "start": 0.4},
                  {"text": "Then the Brute showed up.", "start": 6.3},
                  {"text": "Worth it for the gold.", "start": 10.9}]
  }
  ```

- `clipforge-launch.mp4` / `.jpg`: the 45 s launch video (made with `/brag`) and its poster (frame 0 of the video).
  Music: Latin Industries by Kevin MacLeod, incompetech.com, CC BY 4.0 https://creativecommons.org/licenses/by/4.0/
- `obs-highlights.gif`: 31.5-39.3 s of the launch video. The clip names and chapters on screen are the real output of
  `scripts/live/engine.py` (the engine behind `obs/clipforge_obs.py`), fed the same `latest.log` with a fake clock.
  The OBS window itself is redrawn (labels copied from the script), not a screen capture.

Both GIFs were made with this command (480 px, 12 fps, 8 s or less, 5 MB or less):

```
ffmpeg -ss S -t 8 -i in.mp4 -vf "fps=12,scale=480:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=128[p];[b][p]paletteuse=dither=bayer" out.gif
```

`-ss 0.04` skips frame 0, which holds the baked-in thumbnail.
