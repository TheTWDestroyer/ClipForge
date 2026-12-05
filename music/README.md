# Music library

ClipForge picks a track from the mood folder that matches the preset or your request, loops/trims it to length,
fades it in and out, and ducks it under narration. Supported: mp3, wav, ogg, m4a, flac, opus, aac.

```
music/hype/        montages, shorts, fights
music/chill/       showcases, builds, 3D-print timelapses
music/epic/        trailers, boss fights
music/cinematic/   slow reveals, scenic shots
music/lofi/        tutorials, background
```

Drop **royalty-free tracks you're allowed to use** into these folders (the audio files are git-ignored).
Good free sources:
- **Pixabay Music**: https://pixabay.com/music/ (free for commercial use, no attribution required; check each track's license)
- **YouTube Audio Library**: YouTube Studio -> Audio Library (filter by "Attribution not required" for monetized uploads)
- Also: Free Music Archive (check CC license per track), Incompetech / Kevin MacLeod (CC-BY: credit in the description)

Tips: tracks with a steady beat work best for `montage` (beat-synced cuts). Name files descriptively
(`hype - neon chase 128bpm.mp3`). A plan can also point at any file: `"music": {"track": "D:/Music/song.mp3"}`.
Run `py -3 scripts/music.py --list` to see what ClipForge finds.
