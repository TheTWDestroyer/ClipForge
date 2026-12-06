# Audit Fixes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Invoke the `ponytail:ponytail` skill before writing any code and follow it.

**Goal:** Fix audit findings 1-6 (3 must-fix, 3 should-fix) and stop tracking JetBrains IDE files.

**Architecture:** Small, local fixes in existing files; no new modules. Each task keeps the file's current structure and adds one plain-assert check in the existing `tests/*.py` style (scripts run with `py -3 tests/<file>.py`, no pytest).

**Tech Stack:** Python 3.9+, ffmpeg/ffprobe, OBS `obspython` (faked in tests).

**Spec:** the ponytail audit in this session (findings 1-6, 8). Summary per task below.

## Global Constraints

- Tests are plain scripts with `assert`, ending in `print("<name>: all checks passed")`. No pytest.
- Tests that need ffmpeg (`tests/smoke.py`, new `tests/test_steam_stitch.py`) need ffmpeg on PATH. In a fresh Git Bash on this machine it is not; open a new terminal after `winget install Gyan.FFmpeg` or add its `bin` to PATH before running them.
- No new dependencies. No new config keys.
- Commit only the files a task names (the working tree has unrelated line-ending-only changes and an untracked `brag-output/`).
- Work on a new branch `audit-fixes` cut from `obs-highlights`.

## Review Focus

1. Steam ring buffer deletes a chunk between listing and reading: stitch must finish, not hang (Task 1 test deletes a middle chunk).
2. ffmpeg killed mid-stitch: the half-written file must never be returned as cached (Task 1: write to `.part.mp4`, rename on success; test asserts no `.part.mp4` remains and the result plays).
3. A replay-saved event arrives with only stale labels queued: clip keeps OBS's name (Task 3 test).
4. Only one of the `piper` / `piper_tts` modules installed: narration and setup hint agree (Task 4 test covers both branches).
5. Final render followed by `--thumbnail-only`: still works after segments are deleted (Task 5: thumbnail-only never reads segments; smoke runs a final render, then asserts segments are gone).

---

### Task 1: Steam stitch never hangs and never caches a half-written file

**Files:**
- Modify: `scripts/sources/steam.py:68-78` (`dash_info`), `scripts/sources/steam.py:139-172` (`prepare`)
- Test: `tests/test_steam_stitch.py` (new)

**Interfaces:**
- Produces: `chunk_numbers(folder: Path) -> list[int]` in `scripts/sources/steam.py`: sorted numbers `N` of existing `chunk-stream0-N.m4s` files. `dash_info` uses it instead of its inline list comprehension (return value unchanged).

- [ ] **Step 1: Write the failing test** `tests/test_steam_stitch.py`

Build a fake Steam DASH folder with ffmpeg, delete a middle chunk, stitch in a thread:

```python
# folder = tmp / "bg_123_20261201_210000"
run(["ffmpeg", "-f", "lavfi", "-i", "testsrc2=s=320x240:r=30:d=12", "-f", "lavfi", "-i", "sine=d=12",
     "-c:v", "libx264", "-g", "30", "-c:a", "aac", "-f", "dash", "-seg_duration", "3",
     "-use_template", "1", "-use_timeline", "0", folder / "session.mpd"])
(folder / "chunk-stream0-00002.m4s").unlink()   # ring buffer deleted it mid-read
rec = {"kind": "background", "extra": {"dash": str(folder)}}
th = threading.Thread(target=lambda: box.append(steam.prepare(rec, tmp / "work")), daemon=True)
th.start(); th.join(60)
assert not th.is_alive(), "stitch hung"
out = box[0]
assert out.is_file() and probe(out)["duration"] > 5          # chunks 1, 3, 4 kept (chunk 4 must not be dropped)
assert not list((tmp / "work" / "steam").glob("*.part.mp4"))
print("steam stitch: all checks passed")
```

- [ ] **Step 2: Run it, expect FAIL**

Run: `py -3 tests/test_steam_stitch.py`
Expected: `AssertionError: stitch hung` (current code swallows `FileNotFoundError` and never closes stdin).

- [ ] **Step 3: Implement**

In `prepare`: iterate `chunk_numbers(folder)` (not `range(first, first + n)`) for both audio (`chunk-stream1-{k:05d}`) and video, skip any file that no longer exists (`if f.is_file()`, as the audio loop already does), close `p.stdin` in a `finally` (ignore `OSError` on close). ffmpeg writes to `part = out.with_suffix(".part.mp4")`; on exit code 0 do `part.replace(out)`; on failure `part.unlink(missing_ok=True)`. Keep the cache name `<...>_{first}_{n}.mp4` from `dash_info`.

- [ ] **Step 4: Run test, expect PASS**

Run: `py -3 tests/test_steam_stitch.py && py -3 tests/test_markers.py`
Expected: `steam stitch: all checks passed`, markers passes.

- [ ] **Step 5: Commit**

```bash
git add scripts/sources/steam.py tests/test_steam_stitch.py
git commit -m "fix: steam stitch skips vanished chunks, never hangs or caches a partial file"
```

---

### Task 2: `music.volume: 0` means silent

**Files:**
- Modify: `scripts/render.py:975`

- [ ] **Step 1: Change** `volume=mopt.get("volume") or s["music_volume"]` to `volume=mopt.get("volume", s["music_volume"])`. One-line trivial fix: no new test (validation already allows `>= 0`).

- [ ] **Step 2: Verify nothing else uses the `or` form**

Run: `grep -n 'get("volume") or' scripts/*.py`
Expected: no output.

- [ ] **Step 3: Commit**

```bash
git add scripts/render.py
git commit -m "fix: music volume 0 is honoured"
```

---

### Task 3: OBS replay labels expire instead of shifting onto later clips

**Files:**
- Modify: `obs/clipforge_obs.py:82-86` (`on_event`), `obs/clipforge_obs.py:103-106` (`run`)
- Test: `tests/test_obs_script.py` (update step 3, add step 3b)

**Interfaces:**
- `S["labels"]` becomes a list of `(label: str, requested_at: float)` tuples.
- Constant `LABEL_TTL = 10` (seconds) in `obs/clipforge_obs.py`.

- [ ] **Step 1: Update and extend the test**

In step 3, the manual append becomes `mod.S["labels"].append(("Death", time.time()))`. Add after step 3:

```python
# 3b. a stale label (its save never produced an event) is dropped, not given to the next clip
rp.write_bytes(b"c")
mod.S["labels"][:] = [("Kill", time.time() - 60)]
on_event(fake.OBS_FRONTEND_EVENT_REPLAY_BUFFER_SAVED)
run_tick()
assert rp.exists() and mod.S["labels"] == [], mod.S["labels"]
rp.unlink()
```

- [ ] **Step 2: Run, expect FAIL**

Run: `py -3 tests/test_obs_script.py`
Expected: FAIL (step 3's tuple label is used as a string, or 3b renames the file).

- [ ] **Step 3: Implement**

`run()` appends `(a["label"], time.time())`. `on_event` on `REPLAY_BUFFER_SAVED`: first drop entries older than `LABEL_TTL` from the front of `S["labels"]`, then, only if one remains, pop it and queue the rename as today.

- [ ] **Step 4: Run, expect PASS**

Run: `py -3 tests/test_obs_script.py && py -3 tests/test_live.py`
Expected: both print "all checks passed".

- [ ] **Step 5: Commit**

```bash
git add obs/clipforge_obs.py tests/test_obs_script.py
git commit -m "fix: OBS replay labels expire after 10 s so they never shift onto later clips"
```

---

### Task 4: One Piper module name everywhere

**Files:**
- Modify: `scripts/tts.py:34-37`, `scripts/setup_check.py:98-102`
- Test: `tests/test_platform.py` (append)

**Interfaces:**
- Produces: `piper_module() -> str` in `scripts/tts.py`: `"piper_tts"` if `importlib.util.find_spec("piper_tts")` else `"piper"`.

- [ ] **Step 1: Write the failing test** (append to `tests/test_platform.py` before its final print)

```python
import importlib.util  # noqa: E402
import tts  # noqa: E402
real = importlib.util.find_spec
try:
    importlib.util.find_spec = lambda n: None if n == "piper_tts" else real(n)
    assert tts.piper_module() == "piper"
    importlib.util.find_spec = lambda n: object() if n == "piper_tts" else real(n)
    assert tts.piper_module() == "piper_tts"
finally:
    importlib.util.find_spec = real
```

- [ ] **Step 2: Run, expect FAIL**

Run: `py -3 tests/test_platform.py`
Expected: `AttributeError: module 'tts' has no attribute 'piper_module'`.

- [ ] **Step 3: Implement**

Add `piper_module()` to `tts.py` (call `importlib.util.find_spec` via the module so the test patch applies). Use it in the `subprocess.run([PY, "-m", piper_module(), ...])` call and in the "voice model missing" hint (`-m {piper_module()}.download_voices`). In `setup_check.py`, import it (`from tts import piper_module`) and use it in the voice-download fix hint on line 102. Leave README/docs as they are.

- [ ] **Step 4: Run, expect PASS**

Run: `py -3 tests/test_platform.py && py -3 scripts/setup_check.py`
Expected: `test_platform: all checks passed`; setup_check runs without error.

- [ ] **Step 5: Commit**

```bash
git add scripts/tts.py scripts/setup_check.py tests/test_platform.py
git commit -m "fix: narration runs whichever piper module setup found"
```

---

### Task 5: Delete render segments after the final encode; previews skip poster baking

Findings 5 and 6 both live at the end of `render()` and are both checked by `tests/smoke.py`, so they share a task.

**Files:**
- Modify: `scripts/render.py:1053-1060`
- Test: `tests/smoke.py`

- [ ] **Step 1: Update the smoke test**

- In section 2 (preview), replace the frame-0 poster check (`poster`/`d0`/`d1` asserts, lines ~95-97) with: preview log says `"(jpg only)"` and the `.jpg` still exists. Capture the log: `log = py(SCRIPTS / "render.py", "short.plan.json", "--preview")`.
- Move the frame-0 poster check (`gray()` comparison) to section 3, on `T / "rec/output/smoke_montage.mp4"` and its `.jpg` (final render, under 180 s, so it bakes).
- After both the preview and the montage render, assert `not list((T / "rec/output/.clipforge_work").rglob("seg_*.mkv"))`.
- Keep the existing `sfx.wav` assert (wavs are kept for the OTIO timeline).

- [ ] **Step 2: Run, expect FAIL**

Run: `py -3 tests/smoke.py`
Expected: FAIL on the `"(jpg only)"` assert.

- [ ] **Step 3: Implement**

Right after the final `run(["ffmpeg", ... str(out)], cwd=work)` call: `for p in segs: p.unlink()`. In the `thumbnail(...)` call on line 1060 add `bake_ok=not preview`.

- [ ] **Step 4: Run, expect PASS**

Run: `py -3 tests/smoke.py && py -3 tests/test_thumbnail.py`
Expected: `smoke: all checks passed (...)`, thumbnail passes.

- [ ] **Step 5: Commit**

```bash
git add scripts/render.py tests/smoke.py
git commit -m "fix: delete render segments after encoding; previews don't bake the poster"
```

---

### Task 6: Stop tracking IDE settings

**Files:**
- Modify: `.gitignore` (replace the `.idea/workspace.xml` line)
- Untrack: `.idea/`, `ClipForge.iml` (files stay on disk)

- [ ] **Step 1:** In `.gitignore`, replace `.idea/workspace.xml` with two lines: `.idea/` and `*.iml`.

- [ ] **Step 2:** `git rm -r --cached .idea ClipForge.iml`

- [ ] **Step 3: Verify**

Run: `git ls-files .idea ClipForge.iml; git status --short .idea ClipForge.iml; ls .idea`
Expected: first two print nothing; `ls` still shows the local files.

- [ ] **Step 4: Commit**

```bash
git add .gitignore
git commit -m "chore: stop tracking JetBrains IDE files"
```

Not in scope: removing these files from past commits (rewriting history). That changes every commit hash on already-pushed branches; do it only if asked, with `git filter-repo --path .idea --path ClipForge.iml --invert-paths` and a force-push.

---

## Final check

Run every test: `for t in tests/test_*.py tests/smoke.py; do py -3 "$t" || echo "FAIL $t"; done`
Expected: every file prints its "all checks passed" line, no `FAIL`.
