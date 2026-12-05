# ffmpeg recipes (what the engine does, and quick manual checks)

The engine builds these filters itself. Use this page to understand the output or debug it, not to hand-edit.

| effect | filter |
|---|---|
| trim | input `-ss IN -t LEN` (accurate when re-encoding) |
| speed | `setpts=(PTS-STARTPTS)/S` + `atempo` chain (each 0.5-2) |
| fill vertical | blur: `split; scale+crop+boxblur` background, `scale=..:force_original_aspect_ratio=decrease` foreground, `overlay` |
| static zoom | `scale=W*Z:H*Z,crop=W:H` |
| zoom ramp / punch | `zoompan=z='A+(B-A)*min(it/D,1)'` / `z='Z*if(gte(it,P),1.25,1)':d=1:s=WxH` |
| shake | `scale` 8% up, then `crop=W:H:x='(iw-ow)/2*(1+sin(t*31))':y=...` |
| grades | vivid `eq=contrast=1.08:saturation=1.35`; cinematic `eq` + teal/orange `colorbalance`; bw `hue=s=0` |
| text | `drawtext=fontfile=..:textfile=txt_N.txt:expansion=none:text_align=C:enable='between(t,a,b)':alpha='fade'` |
| transitions | `xfade=transition=T:duration=D:offset=O` + `acrossfade=d=D`; cuts use `concat`. Every input is first set to `settb=AVTB` (concat outputs 1/1000000 and xfade needs equal timebases) |
| ducking | `sidechaincompress` keyed by the narration (music: ratio 10, game audio: ratio 4) |
| mix | `amix=normalize=0` + `alimiter=limit=0.95` |
| logo | `scale=W*k:-1,format=rgba,colorchannelmixer=aa=OP` then `overlay` |
| scene cuts | `fps=4,scale=256:-2,scdet=threshold=12` |
| loudness | `asetnsamples` + `astats` per 0.5 s, `silencedetect=n=-40dB:d=1.5` |

Intermediate segments are lossless-ish x264 (`crf 14`) + PCM in MKV, so cuts and crossfades stay frame-accurate.

## Manual checks
```bash
ffprobe -v error -show_entries format=duration:stream=codec_name,width,height -of compact out.mp4
ffmpeg -ss 12.5 -i out.mp4 -frames:v 1 frame.png              # look at a frame
ffmpeg -i out.mp4 -af volumedetect -f null - 2>&1 | findstr volume   # levels
ffprobe -v error -show_chapters -of json recording.mp4         # OBS chapter markers
```

## Windows notes
- drawtext reads text from files written with `\n` only. `\r\n` makes double line spacing.
- Font paths in filters escape the drive colon: `fontfile='C\:/Windows/Fonts/impact.ttf'`.
- The engine runs ffmpeg inside the work folder and uses relative file names, so it never escapes other paths.
