---
name: clipforgeslim
description: Token-light ClipForge. Same engine and output as /clipforge, but reads a compact analysis brief, fewer contact sheets, and skips the preview for short edits. Use for "/clipforgeslim ...", or when the user wants a ClipForge edit with fewer tokens / faster.
argument-hint: "make a 5 min montage from my last session, only kills"
---

# ClipForge (slim)

Same job as `/clipforge`, with fewer tokens. `PY` = `py -3` on Windows, `python3` elsewhere.
`SCRIPTS` = `${CLAUDE_SKILL_DIR}/../../scripts/`. `REFS` = `${CLAUDE_SKILL_DIR}/../clipforge/references/`.
If something here is unclear or fails (first-time setup, a new game profile, FilmCraft), read
`${CLAUDE_SKILL_DIR}/../clipforge/SKILL.md` for that step only.

1. **Request.** Get footage, preset (`short-highlight`, `montage`, `showcase`, `trailer`, `tutorial`), target length,
   format, tone, filters ("only kills"). Ask at most one question, only if the preset or length is unclear.
   Narration and captions are on unless the user says otherwise.
2. **Footage.** A path, or `PY SCRIPTS/footage.py latest --game <game>`. Say which file you used.
3. **Analyze.** `PY SCRIPTS/analyze.py "<path or id>" --slim [--profile p] [--brand B]`.
   Add `--transcribe --device cuda` only for tutorials or mic commentary. With game-log or hotkey markers and no
   need to see the footage, add `--no-frames`.
   It prints one compact JSON: `candidates` as `[in, out, types, labels, score, "MUST"?]` (top 25 by score, in time
   order), `loud` moments, and `sheets`, which are only the contact sheets showing those candidates.
   **Do not read analysis.json.** Work from that JSON alone.
4. **Look.** Open only the listed `sheets`. Open another sheet only if a candidate is unclear or the time
   doesn't fill. Vision markers are low-confidence.
5. **Plan.** Clips go around the candidates (`MUST` = manual markers, always include them). Hit the target length
   within 10% (`sum(out - in) / speed`, minus transitions). Read `REFS/edit-plan-schema.md` once, then write
   `<analysis dir>/<name>.plan.json` with `"analysis"` set to the analysis path. Montage: narration is hook + outro only.
   Run `PY SCRIPTS/render.py <plan> --validate --voice` (just `--validate` without narration) and fix what it reports.
6. **FilmCraft?** If `PY SCRIPTS/filmcraft.py editable <plan>` prints `yes`: no preview; `PY SCRIPTS/filmcraft.py build <plan>`,
   tell the user "It's open in FilmCraft. Change anything, **save**, then tell me to render the final.", and on that
   request run `PY SCRIPTS/filmcraft.py export <plan>`. Ask before `build --force` (it replaces their edits). Else:
   **Render.** Target up to 5 min: no preview, final straight away. Longer: one `--preview`, check 2 frames, then
   the final. Before the final, fill in `share` (3 titles, a description, hashtags) and `thumbnail.text` for YouTube.
   Final: `PY SCRIPTS/render.py <plan>` (it uses the NVIDIA encoder automatically when no other app is using it).
7. **Report.** The MP4 path, its length, the `.share.md` path, and anything skipped, in 3-5 lines. For changes,
   edit the plan and re-render. Never re-analyze.

Rules: everything stays local; never touch the source recordings; fix script errors through the plan.
