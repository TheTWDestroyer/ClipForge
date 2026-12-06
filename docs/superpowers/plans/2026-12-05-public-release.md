# Public Release QoL Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Invoke the `ponytail:ponytail` skill before writing any code and follow it.

**Goal:** Make ClipForge installable and usable by strangers: one-step install, readable errors, macOS/Linux support, music that works out of the box, captions on by default with an accessible style, a YouTube trending lookup, and demo media in the README.

**Architecture:** Every change extends what exists: shared helpers go in `scripts/cf.py`, the renderer reads new plan keys in `scripts/render.py`, and new standalone tools are scripts in `scripts/` driven by `skills/clipforge/SKILL.md`. Network access is stdlib `urllib` only. No new pip dependencies.

**Tech Stack:** Python 3.9+ stdlib, ffmpeg 6+ (drawtext `text_align` needs 6.1+), PowerShell 5.1 (Windows installer), POSIX sh (macOS/Linux installer), YouTube Data API v3.

**Spec:** the user's request of 2026-12-05 (one-step installer, plain-English errors, non-Windows support, bundled royalty-free music, README example videos, captions on by default plus a larger high-contrast caption style, YouTube trending lookup), plus the assistant's reply before it that defined each item.

## Global Constraints

- Free and local wherever possible. The trending lookup is the only new network call, and it needs the user's own free API key.
- No new pip dependencies. HTTP uses `urllib.request`.
- Secrets never go into the repo. The YouTube key is read from env `YOUTUBE_API_KEY` first, then from `config.json` `youtube.api_key` (git-ignored).
- Tests are plain scripts in the existing style: `py -3 tests/test_<x>.py`. They print `<name>: all checks passed` and need no network.
- Music: see the polish-pack plan (CC BY 4.0 / CC0, bundled, credits recorded).
- Keep `config.example.json` free of personal data.
- Commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **Trending lookup with no key, a wrong key, exhausted quota, or no internet** → one plain sentence saying what to do. No traceback, and the rest of ClipForge is unaffected. (Task 6 tests the error mapping with fake HTTP errors.)
2. **A `config.json` with Windows paths (`%APPDATA%`, `C:/...`) used on macOS/Linux** → missing folders are skipped with a setup_check warning, never a crash. (Task 2 test.)
3. **A profile font missing on this machine** → `find_font` falls back to a font that exists, or raises a CFError naming the font and how to install it. ffmpeg must never get a dead path. (Task 2 test.)
4. **Running the installer twice, or after a partial failure** → finished steps are skipped and the rest continues. A failed pip or voice download gives a warning, not an aborted install. (Task 5.)
5. **Captions "auto" on a plan with neither narration nor a transcript** → renders with no captions and no error. (Task 3 test.)

---

### Task 1: Plain-English errors

**Files:**
- Modify: `scripts/cf.py` (`run`, `main_guard`, new `explain`)
- Test: `tests/test_errors.py`

**Interfaces:**
- Produces: `cf.explain(stderr: str) -> str | None`, which maps known ffmpeg/ffprobe failure text to one plain sentence plus a fix. `cf.ERROR_LOG = Path.home()/".clipforge"/"last_error.log"`.

- [ ] **Step 1: Write the failing test** `tests/test_errors.py`:
```python
assert "disk is full" in explain("...No space left on device")
assert "isn't a video ClipForge can read" in explain("moov atom not found\nInvalid data found when processing input")
assert "being used by another program" in explain("Permission denied")
assert "font" in explain("Cannot find a valid font for the family")
assert explain("some unknown failure") is None
# main_guard: an unexpected exception -> exit message names last_error.log, traceback written there
```
- [ ] **Step 2: Run** `py -3 tests/test_errors.py`. Expected: ImportError (`explain` is not defined).
- [ ] **Step 3: Implement.**
  - `explain`: an ordered table of `(substring, message)`. Cover: `No space left`, `Invalid data found` / `moov atom not found` (the file is unfinished or corrupt, e.g. OBS crashed mid-record: remux it in OBS with File > Remux), `Permission denied`, `No such file or directory`, `Unknown encoder` (ffmpeg build lacks libx264: install the full build), `Cannot find a valid font`, `Conversion failed!` combined with `out of memory`.
  - `run`: when `explain()` returns text, raise `CFError(f"{msg}\n(details: {tail last 3 lines})")`. Otherwise keep the current message.
  - `main_guard`: keep CFError as is. On `KeyboardInterrupt`, exit with "stopped". On any other `Exception`, write `traceback.format_exc()` to `ERROR_LOG` and exit with `"Something unexpected went wrong ({type}: {e}). Full details: {ERROR_LOG}. Please include that file if you report a bug."`.
- [ ] **Step 4: Run** `py -3 tests/test_errors.py`, `py -3 tests/smoke.py` and `py -3 -m pyflakes scripts tests`. Expected: all pass.
- [ ] **Step 5: Commit** `feat: plain-English error messages`.

### Task 2: macOS / Linux support (paths and fonts)

**Files:**
- Modify: `scripts/cf.py` (new `find_font`, `PY`), `scripts/render.py:251` (font lookup), `scripts/analyze.py:79,188`, `scripts/setup_check.py` (`detect`, ffmpeg fix text, FilmCraft check Windows-only), `scripts/markers/hotkey_log.py` (clear CFError when not on Windows), `profiles/default.json`, `profiles/minecraft.json` (`fonts` become family names), `skills/clipforge/SKILL.md` (Python command), `skills/clipforge/references/profile-schema.md`
- Test: `tests/test_platform.py`

**Interfaces:**
- Produces: `cf.find_font(spec: str) -> str`. `spec` is an existing file path (returned as is) or a family key `"title" | "body" | "symbol"` / a family name such as `"Impact"`. Resolution: the path, then per-OS candidate files, then the per-OS fallback. If nothing is found, raise `CFError` naming the font and the install command.
- Produces: `cf.PY` = `"py -3"` on Windows, else `"python3"` (used in fix texts and the SKILL).

- [ ] **Step 1: Write the failing test** `tests/test_platform.py`:
```python
assert find_font(existing_tmp_ttf) == existing_tmp_ttf
# with FONT_DIRS monkeypatched to a temp dir holding DejaVuSans-Bold.ttf:
assert find_font("body").endswith("DejaVuSans-Bold.ttf")
# no fonts at all -> CFError mentioning "fonts-dejavu" (Linux) / the font name
# setup_check.detect() with APPDATA unset and HOME = empty temp dir -> returns empty lists, no exception
# steam/obs/minecraft scans with a config holding "C:/nope" folders on a non-existent path -> []
```
- [ ] **Step 2: Run** `py -3 tests/test_platform.py`. Expected: FAIL (no `find_font`).
- [ ] **Step 3: Implement `find_font`.**
  - Candidates per role, first hit wins:
    - title: `impact.ttf` (Windows), `Impact.ttf` (macOS `/System/Library/Fonts/Supplemental`), `DejaVuSans-Bold.ttf` / `LiberationSans-Bold.ttf` (Linux)
    - body: `arialbd.ttf`, `Arial Bold.ttf`, `DejaVuSans-Bold.ttf`
    - symbol: `seguisym.ttf`, `Apple Symbols.ttf`, `DejaVuSans.ttf` (it contains ☠)
  - `FONT_DIRS`:
    - Windows: `%WINDIR%/Fonts`, `%LOCALAPPDATA%/Microsoft/Windows/Fonts`
    - macOS: `/System/Library/Fonts`, `/System/Library/Fonts/Supplemental`, `/Library/Fonts`, `~/Library/Fonts`
    - Linux: `rglob` under `/usr/share/fonts`, `~/.local/share/fonts`, `~/.fonts`
  - Cache the results with `functools.lru_cache`.
  - Profiles keep working with old absolute paths. Change the shipped profiles to `"fonts": {"title": "title", "body": "body", "symbol": "symbol"}`.
- [ ] **Step 4: Use `find_font` everywhere a font path is used.**
  - `render.py:251`: `find_font(prof fonts value or role)`. Also the symbol font in `auto_callouts`.
  - `analyze.py`: `find_font("body")`.
  - `setup_check`: the profile font check calls `find_font` and reports its CFError.
- [ ] **Step 5: Make `setup_check.detect()` OS-aware.**
  - OBS ini: `%APPDATA%/obs-studio`, `~/Library/Application Support/obs-studio`, `~/.config/obs-studio`.
  - Steam userdata: Windows path, `~/Library/Application Support/Steam/userdata`, `~/.local/share/Steam/userdata`, `~/.steam/steam/userdata`.
  - Minecraft: `%APPDATA%/.minecraft`, `~/Library/Application Support/minecraft`, `~/.minecraft`, plus the Prism/Modrinth equivalents under the same roots.
  - NVIDIA: Windows only.
  - The ffmpeg fix text: `brew install ffmpeg` / `sudo apt install ffmpeg` by `sys.platform`.
  - The FilmCraft check runs on Windows only.
- [ ] **Step 6: Clear Windows-only failures.**
  - `hotkey_log.listen()` on a non-Windows OS: raise `CFError("Hotkey markers need Windows for now. On macOS/Linux use OBS chapter markers or Steam's marker key instead.")`.
  - SKILL.md: the scripts run with "`py -3` on Windows, `python3` elsewhere". Replace the hard-coded `py -3` lines with `PY`.
- [ ] **Step 7: Run** the new test, `tests/test_markers.py`, `tests/smoke.py` and pyflakes. Expected: all pass, and the smoke render is unchanged on Windows.
- [ ] **Step 8: Commit** `feat: macOS/Linux paths and font lookup`.

### Task 3: Captions on by default and an accessible caption style

**Files:**
- Modify: `scripts/render.py` (`validate` around line 212, the captions selection around line 701, `text_filter` caption sizing/box, `PLAN_KEYS`), `scripts/presets.json` (no change unless a preset needs `captions: "none"`), `config.example.json` (`defaults.caption_style`), `skills/clipforge/references/edit-plan-schema.md`, `skills/clipforge/SKILL.md`, `README.md`
- Test: extend `tests/smoke.py`

**Interfaces:**
- Produces:
  - Plan key `captions` gains `"auto"`, which is the new default: narration lines if any exist, else the transcript if the analysis has one, else none.
  - New plan key `caption_style`: `"standard"` (default) or `"accessible"`. The accessible style is 1.4× caption size, max 2 lines, `#FFFF00` text on an opaque `#000000` box (`boxborderw` = 0.3 × fontsize), outline 0, positioned at `caption`.

- [ ] **Step 1: Extend the smoke test.**
  - Render the short plan with no `captions` key and narration present. Assert the summary line shows `captions: auto (narration)`.
  - Render a plan with no narration and no transcript. It must render, and the summary shows `captions: auto (none)`.
  - Validate the plan with `"caption_style": "accessible"`.
  - Grab a frame during a caption with ffmpeg and assert the mean of its bottom-third region contains yellow pixels (R>200, G>200, B<80).
- [ ] **Step 2: Run** `py -3 tests/smoke.py`. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - Resolve `"auto"` in one place, before the existing `caps = (...)` selection.
  - The accessible style is a style override applied inside `text_filter` when `o["style"] == "caption"` and the plan sets accessible. It is passed down through `s["caption_style"]`, set in `settings_for` from plan > `config.defaults.caption_style` > `"standard"`.
  - `validate` accepts `auto` and rejects an unknown `caption_style`.
- [ ] **Step 4: Update docs.**
  - SKILL step 1: "captions are on; say 'no captions' for none; 'bigger captions' / 'accessible captions' → `caption_style: accessible`".
  - Schema table rows for both keys.
  - README Accessibility section.
- [ ] **Step 5: Run** `tests/smoke.py` and pyflakes. Expected: pass.
- [ ] **Step 6: Commit** `feat: captions on by default, accessible caption style`.

### Task 4: Starter music (replaced)

Replaced by Task 1 of `2026-12-05-polish-pack.md`, which bundles CC BY 4.0 / CC0 tracks in the repo. That removes the download step, `fetch_music.py` and `music/tracks.json` from this plan.

### Task 5: One-step installer

**Files:**
- Create: `requirements.txt`, `install.ps1`, `install.sh`
- Modify: `README.md` (Setup becomes "run one command", with the manual steps kept below it), `skills/clipforge/SKILL.md` step 0 (on FAIL, suggest the installer first)

**Interfaces:**
- Consumes: `scripts/setup_check.py --write-config`, `cf.PY` (Task 2).
- Produces: `requirements.txt` with `piper-tts`, `edge-tts`, `faster-whisper`, `opencv-python-headless`, `numpy`, `opentimelineio` (all optional for the core; a comment says so).

- [ ] **Step 1: Write `install.ps1`.** Each step prints `[ok]`, `[skip]` or `[warn]` and is skipped when already done:
  1. Python ≥ 3.9 via `py -3`, else `winget install -e --id Python.Python.3.12`.
  2. ffmpeg on PATH or in the winget package dir, else `winget install -e --id Gyan.FFmpeg`. Then refresh `$env:Path` from the machine and user env for this session.
  3. `py -3 -m pip install --user -r requirements.txt`.
  4. The Piper voice `en_US-ryan-high` into `~/.clipforge/voices`, if missing.
  5. `py -3 scripts/setup_check.py --write-config`.
  6. Print the two `/plugin` commands with this folder's real path.

  winget missing → print the manual link and continue. A failed step → `[warn]` and continue. The exit code is non-zero only when Python or ffmpeg is still missing.
- [ ] **Step 2: Write `install.sh`** with the same steps:
  - ffmpeg via `brew` (macOS) or `apt-get`/`dnf`/`pacman` (detect which exists; use `sudo` only for that one command, and print it before running).
  - `python3 -m pip install --user -r requirements.txt`. If that fails with "externally-managed-environment", create a venv in `~/.clipforge/venv` and say so.
  - Font check: on Linux, warn if no DejaVu fonts (`fonts-dejavu-core`).
- [ ] **Step 3: Verify on Windows.**
  - Run `powershell -ExecutionPolicy Bypass -File install.ps1` twice. The second run must show only `[skip]`/`[ok]` and finish in under 30 s.
  - `py -3 tests/smoke.py` passes afterwards.
  - Run `sh -n install.sh` for a syntax check. If shellcheck is available, run it too. Note in the README that macOS/Linux were not run on real machines.
- [ ] **Step 4: Commit** `feat: one-step installers`.

### Task 6: YouTube trending lookup

**Files:**
- Create: `scripts/trending.py`, `skills/clipforge/references/trending.md`
- Modify: `config.example.json` (`"youtube": {"api_key": "", "region": "US"}`), `scripts/setup_check.py` (optional check "YouTube API key"), `skills/clipforge/SKILL.md` (when to use it), `README.md` (getting a free key)
- Test: `tests/test_trending.py`, with recorded fixtures `tests/fixtures/yt_videos.json` and `tests/fixtures/yt_search.json` (hand-written, a few items each)

**Interfaces:**
- Produces:
  - `trending.fetch(region: str, query: str | None, key: str, max_results: int = 50, opener=urllib.request.urlopen) -> list[dict]`
  - `trending.summarize(items: list[dict]) -> dict`
  - CLI: `trending.py [--region US] [--query "minecraft"] [--max 50] [--json]`
- API calls:
  - No query: `videos.list?part=snippet,contentDetails,statistics&chart=mostPopular&videoCategoryId=20&regionCode=R&maxResults=N` (category 20 = Gaming; 1 quota unit).
  - With query: `search.list?part=id&type=video&order=viewCount&publishedAfter=<now-14d>&q=Q&maxResults=N&regionCode=R` (100 units), then `videos.list?id=...` for the details.
- Item shape after `fetch`: `{id, title, channel, published, duration_s, views, likes, comments, tags, thumbnail, is_short}`. `is_short` = `duration_s <= 180`. Parse the ISO-8601 `PT#M#S` duration with a regex.
- `summarize` output:
```
{count, median_duration_s, short_share, median_views,
 duration_buckets: {"<1m", "1-3m", "3-10m", "10-20m", ">20m"},
 title: {median_length, caps_share, has_number_share, has_emoji_share, question_share, top_words: [(word, n)] (stopwords removed)},
 top_tags: [(tag, n)],
 examples: top 5 by views per day since published (title, channel, views, duration)}
```

- [ ] **Step 1: Write the failing test** `tests/test_trending.py`:
```python
items = fetch("US", None, "KEY", opener=fake_opener(fixture("yt_videos.json")))
assert items[0]["duration_s"] == 754 and items[0]["is_short"] is False   # PT12M34S
s = summarize(items)
assert s["count"] == len(items) and 0 <= s["short_share"] <= 1
assert s["title"]["top_words"][0][0] not in {"the", "a", "and"}
# query path: fake opener answers search.list then videos.list; the second URL contains the ids from the first
# errors: HTTP 400 keyInvalid -> CFError containing "API key"; 403 quotaExceeded -> "daily quota"; URLError -> "no internet"
# no key anywhere -> CFError with the 3-step "get a free key" instructions
```
- [ ] **Step 2: Run** `py -3 tests/test_trending.py`. Expected: FAIL.
- [ ] **Step 3: Implement `trending.py`.**
  - Key lookup order: `YOUTUBE_API_KEY` env var, then `load_config()["youtube"]["api_key"]`.
  - Read the JSON error body's `error.errors[0].reason` to choose the message.
  - Cache the response in `~/.clipforge/trending/<region>_<query or 'gaming'>.json` for 6 h (`--refresh` bypasses the cache).
  - The default output is a short human report. `--json` prints the summary dict.
  - The key must never appear in the output or in cached files: build the cache key without it, and strip it from any error text.
- [ ] **Step 4: Write `references/trending.md` and the SKILL step.**
  - Trigger: "trending style", "what's popular", "make it like what's trending", "optimize for YouTube".
  - Run `trending.py --query "<game>"`, then turn the summary into choices and show them in the plan summary:
    - preset and length (match the median duration bucket)
    - Short vs long (`short_share`)
    - hook text style (caps/number/question shares)
    - title suggestions in the dominant patterns
  - Say plainly that trends are a guide and views aren't guaranteed.
  - The reference explains how to get a key: Google Cloud console → new project → enable "YouTube Data API v3" → Credentials → API key → set `YOUTUBE_API_KEY` or `config.json` `youtube.api_key`. Free quota is 10,000 units/day, which is about 99 query lookups or 10,000 plain chart lookups.
- [ ] **Step 5: Run** the test and pyflakes. If the user has given a key, also run one live `trending.py --query minecraft` and check the report looks sane.
- [ ] **Step 6: Commit** `feat: YouTube trending lookup`.

### Task 7: Example videos in the README

**Files:**
- Create: `docs/media/` (GIFs ≤ 5 MB each, plus `docs/media/README.md` holding the one ffmpeg command that made them)
- Modify: `README.md` (an Examples section at the top)

**Interfaces:**
- Consumes: the final renders from the user's own footage (all features above).

- [x] **Step 1 (replaced 2026-12-05):** the user chose the `/brag` launch video instead of their own footage. Its gameplay is synthetic, so no recordings, chat or usernames go public.
- ~~**Step 1: Ask the user**~~ which recordings they're happy to make public (Minecraft plus one other game) and which server brand, if any, may appear. Don't pick footage yourself: recordings can show chat, usernames and server IPs.
- [x] **Step 2 (replaced):** a `short-highlight` rendered by ClipForge from that synthetic footage, plus the launch video's OBS-script scene.
- ~~**Step 2: Render two examples with `/clipforge`.**~~ A 20-30 s `short-highlight` (shorts format, accessible captions) and a `montage` (youtube format). Review the frames for usernames/chat the user wouldn't want public; blur them with a `crop` or choose different clips.
- [x] **Step 3: Make GIF previews.** Use 480 px wide, 12 fps, ≤ 8 s each:
  `ffmpeg -ss S -t 8 -i in.mp4 -vf "fps=12,scale=480:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=128[p];[b][p]paletteuse=dither=bayer" out.gif`. Check each is ≤ 5 MB.
- [x] **Step 4: Add the Examples section to the README.** Put the GIFs side by side with a caption and the exact `/clipforge` request that made each. Full MP4s go in a GitHub release or YouTube link, not in git.
- [ ] **Step 5: Commit** `docs: README examples`.
