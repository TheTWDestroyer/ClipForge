# Footage sources (`scripts/sources/`)

`py -3 scripts/footage.py list|latest|prepare` lists every source, newest first. A recording has `id`, `source`,
`kind`, `path`, `start` (UTC epoch of the first frame), `duration`, `game`, and `markers`.

## OBS (`obs.py`)
Folders: `config.json` `sources.obs.folders` (auto-detected from OBS `basic.ini`). The start comes from the
filename timestamp, found anywhere in the name, so `Replay 2025-07-12 22-27-54.mkv` works too. The pattern is
`filename_format` (Python strftime; OBS default `%CCYY-%MM-%DD %hh-%mm-%ss` = `%Y-%m-%d %H-%M-%S`). Fallback:
file creation time. Replay-buffer files (stem starts with `sources.obs.replay_prefix`, default `Replay`) are named by
save time, so start = name time - probed duration. OBS files have no game name. Chapters: `markers/obs_chapters.py`.

## Steam Game Recording (`steam.py`)
Folder: `.../Steam/userdata/<id>/gamerecordings`. Reverse-engineered layout (Steam client, 2026):
```
gamerecordings/
  gamerecording.pb                       protobuf index of timelines
  timelines/timeline_<appid><YYYYMMDD_HHMMSS>.json
  video/bg_<appid>_<YYYYMMDD_HHMMSS>/    background recording (UTC folder time). MPEG-DASH: session.mpd,
                                         init-stream0/1.m4s, chunk-stream0/1-NNNNN.m4s (3 s each). A RING BUFFER:
                                         old chunks get deleted, so the first chunk number is > 1
  clips/clip_<appid>_<YYYYMMDD_HHMMSS>/  saved clips: clip.pb (field 3 = UTC start, 7 = title, 1.5.3 = ms),
                                         timelines/ (copy), video/bg_*/ (DASH; <Period start> = offset in that bg)
```
- **Raw stitching works.** init segment + chunks are byte-concatenated (fragmented MP4) and stream-copied to MP4
  (`-avoid_negative_ts make_zero`), with no re-encode. Tested on a real clip and on a live ring buffer. ffmpeg's
  own DASH demuxer reads only the first segment of these manifests, so it isn't used. Stitched files are cached in
  `~/.clipforge/work/steam/`. A 30-min background buffer at 22 Mbit/s is about 5 GB.
- **Exported MP4s** ("Game - 2026-07-03 12-54-05 PM.mp4") in `export_folders` are matched to their clip.pb title,
  which gives an exact start.
- Clips whose video folder Steam already deleted (only clip.pb left) are skipped.
- Game names come from `steamapps/appmanifest_<appid>.acf`.
- Risk: the format is undocumented and can change with any Steam update. If stitching fails, export the clip from
  Steam (Recordings & Screenshots -> Export) and use the MP4.

## NVIDIA app (`nvidia.py`)
Folders: `sources.nvidia.folders` (default `~/Videos`, searched recursively). Accepted names:
`Game - 2026-08-17 6-36-55 PM.mp4`, `Game - ... PM - Death.mp4` (Highlights event in the name),
legacy `Game 2024.01.02 - 13.45.12.03.DVR.mp4`. The name time is the clip start (checked: start + duration =
file modified time). The MP4s carry no event metadata (tags checked), so the name suffix is the only event source.
Each clip becomes a `highlight` marker range, plus an event marker at 75% of the clip when the name has one (the
exact moment isn't stored). Steam exports use the same naming. They're claimed by `steam.py` first.

## Any file (`generic.py`)
Any path: start = modified time - duration.
