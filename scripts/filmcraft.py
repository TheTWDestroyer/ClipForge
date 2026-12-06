"""Build an editable FilmCraft project from an edit plan, and export the final video from it.

  py -3 filmcraft.py editable <plan>                       yes/no: is FilmCraft editable mode on for this plan
  py -3 filmcraft.py build <plan> [--format X] [--force] [--no-open]
  py -3 filmcraft.py export <plan> [--format X]

FilmCraft's headless engine (`filmcraft-cli mcp`, MCP over stdio) runs a list of command steps; each step can use
ids returned by earlier ones as {"$": "<step name>.<path>"}.
"""
import argparse
import json
import queue
import subprocess
import sys
import tempfile
import threading
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cf import CFError, filmcraft_cli, load_config, main_guard, probe  # noqa: E402


class Session:
    """One headless FilmCraft engine; state (project, ids) lives as long as the process."""

    def __init__(self, cli, timeout=600):
        self.cli, self.n, self.timeout = cli, 0, timeout  # timeout: seconds one command may take

    def __enter__(self):
        self.err = tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace")
        self.p = subprocess.Popen([str(self.cli), "mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=self.err, text=True, encoding="utf-8", errors="replace")
        self.lines = queue.Queue()
        threading.Thread(target=lambda: [self.lines.put(ln) for ln in iter(self.p.stdout.readline, "")] + [self.lines.put("")],
                         daemon=True).start()
        try:
            self._rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                     "clientInfo": {"name": "clipforge", "version": "1"}})
            self._send({"jsonrpc": "2.0", "method": "notifications/initialized"}, "initialize")
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *exc):
        try:
            self.p.stdin.close()
            self.p.wait(10)
        except (OSError, subprocess.TimeoutExpired):
            self.p.kill()
        self.err.close()

    def _died(self, what):
        try:
            code = self.p.wait(2)
        except subprocess.TimeoutExpired:
            code = None
        self.err.seek(0)
        tail = " | ".join(self.err.read().strip().splitlines()[-3:])
        return CFError(f"FilmCraft stopped during {what} (exit code {code})" + (f": {tail}" if tail else ""))

    def _send(self, msg, what):
        try:
            self.p.stdin.write(json.dumps(msg) + "\n")
            self.p.stdin.flush()
        except OSError:
            raise self._died(what) from None

    def _rpc(self, method, params):
        self.n += 1
        what = params.get("arguments", {}).get("id", method) if isinstance(params, dict) else method
        self._send({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params}, what)
        while True:
            try:
                line = self.lines.get(timeout=self.timeout)
            except queue.Empty:
                self.p.kill()
                raise CFError(f"FilmCraft didn't answer {what} within {self.timeout} s: stopped it") from None
            if not line:
                raise self._died(what)
            if not line.startswith("{"):
                continue  # a notice, not a protocol message
            r = json.loads(line)
            if r.get("id") == self.n:
                return r

    def run(self, cid, params):
        r = self._rpc("tools/call", {"name": "command_run", "arguments": {"id": cid, "params": params}})
        if "error" in r:
            raise CFError(f"FilmCraft {cid}: {r['error'].get('message')}")
        res = r["result"]
        text = "".join(c.get("text", "") for c in res.get("content", []))
        if res.get("isError"):
            raise CFError(f"FilmCraft {cid}: {text}")
        return json.loads(text) if text.strip() else {}


def resolve(params, results):
    """Replace every {"$": "name.a.0"} with that value from an earlier step's result."""
    if isinstance(params, dict):
        if set(params) == {"$"}:
            name, *path = params["$"].split(".")
            if name not in results:
                raise CFError(f"step reference to unknown result '{name}'")
            v = results[name]
            for k in path:
                v = v[int(k)] if isinstance(v, list) else v[k]
            return v
        return {k: resolve(v, results) for k, v in params.items()}
    if isinstance(params, list):
        return [resolve(v, results) for v in params]
    return params


def run_steps(steps, session):
    """Run steps in order, storing each result under its "as" name; stop at the first failure, naming the step."""
    results = {}
    for n, st in enumerate(steps, 1):
        try:
            r = session.run(st["id"], resolve(st.get("params") or {}, results))
        except CFError as e:
            raise CFError(f"FilmCraft build failed at step {n} ({st['id']}): {e}") from None
        if st.get("as"):
            results[st["as"]] = r
    return results


def editable_for(plan, cfg, log=print):
    """Plan key "filmcraft" wins over config filmcraft.editable; needs filmcraft-cli."""
    on = plan.get("filmcraft", (cfg.get("filmcraft") or {}).get("editable", False))
    if on and not filmcraft_cli(cfg):
        log("FilmCraft editable mode is on but filmcraft-cli wasn't found: rendering with ClipForge")
        return False
    return bool(on)


def paths(prep, fmt=None):
    """(<name>.fcproj, <name>.mp4 base, work dir): the project sits next to where the MP4 goes, same stem.
    A plan-named output gets _<format> for --format, so each size keeps its own project."""
    import render
    plan = prep["plan"]
    mp4 = render.abspath(plan, Path(plan["output"]) if plan.get("output") else render.default_output(plan, plan["preset"]))
    if plan.get("output") and fmt:
        mp4 = mp4.with_name(f"{mp4.stem}_{fmt}{mp4.suffix}")
    return mp4.with_suffix(".fcproj"), mp4, mp4.parent / ".clipforge_work" / mp4.stem


def build(plan_path, fmt=None, force=False, open_app=True, log=print):
    import fcmap
    import render
    cli = filmcraft_cli(load_config()) or _missing()
    prep = render.prepare(plan_path, fmt, log)
    proj, _, work = paths(prep, fmt)
    stamp = work / "filmcraft_built.txt"  # mtime of the project as ClipForge last saved it
    if not force and proj.is_file() and (not stamp.is_file() or proj.stat().st_mtime > float(stamp.read_text()) + 1):
        raise CFError(f"the FilmCraft project has edits newer than the last build: {proj}. "
                      "Rebuilding replaces them; run again with --force to do it.")
    clips = prep["clips"]
    starts, total = render.timeline(clips, [render.clip_len(c) for c in clips], prep["s"])
    work.mkdir(parents=True, exist_ok=True)
    m = render.media(prep, starts, total, work, log)
    with Session(cli) as fc:
        fonts = {f["family"] for f in fc.run("fonts.list", {})}
        steps, unmapped = fcmap.commands(prep, m, starts, total, fonts)
        proj.parent.mkdir(parents=True, exist_ok=True)
        run_steps(steps + [{"id": "file.saveAs", "params": {"path": proj.as_posix()}}], fc)
    stamp.write_text(str(proj.stat().st_mtime))
    log(f"FilmCraft project: {proj}  ({total:.1f}s, {len(steps)} steps)")
    if unmapped:
        log("not in the FilmCraft project: " + ", ".join(unmapped))
    app = cli.with_name("filmcraft.exe")
    if open_app and app.is_file():
        subprocess.Popen([str(app), str(proj)])
    return proj


def export(plan_path, fmt=None, log=print):
    import music
    import render
    cli = filmcraft_cli(load_config()) or _missing()
    prep = render.prepare(plan_path, fmt, log)
    proj, mp4, work = paths(prep, fmt)
    if not proj.is_file():
        raise CFError(f"no FilmCraft project yet: run build first ({proj})")
    log(f"exporting {proj} (saved {datetime.fromtimestamp(proj.stat().st_mtime):%Y-%m-%d %H:%M:%S})")
    s, plan, clips = prep["s"], prep["plan"], prep["clips"]
    out = render.unique(mp4)
    script = [{"id": "file.open", "params": {"path": proj.as_posix()}},
              {"id": "file.exportMedia", "params": {"path": out.as_posix(), "format": "h264", "width": s["width"],
                                                    "height": s["height"], "burnCaptions": True, "captionSidecar": "srt",
                                                    "hardwareEncoding": "auto" if render.has_nvenc() else "off"}}]
    r = subprocess.run([str(cli), "--compact", "run", "-"], input="\n".join(json.dumps(x) for x in script),
                       capture_output=True, text=True, encoding="utf-8")
    bad = [ln for ln in r.stdout.splitlines() if ln.startswith("{") and not json.loads(ln).get("ok")]
    if r.returncode or bad or not out.is_file():
        raise CFError("FilmCraft export failed:\n" + "\n".join(bad or r.stderr.strip().splitlines()[-5:]))
    starts, total = render.timeline(clips, [render.clip_len(c) for c in clips], s)
    marks = [render.clip_markers(c, prep["src"], prep["marks"]) for c in clips]
    work.mkdir(parents=True, exist_ok=True)
    if plan.get("thumbnail", {}) is not False:
        render.thumbnail(out, plan, s, clips, starts, [render.clip_len(c) for c in clips], total, marks, work, [], log,
                         bake_ok=False)
    share = render.write_share(out, plan, render.chapters(clips, starts, total, marks, plan.get("story")),
                               music.credit(prep["track"]) if prep["track"] else None)
    got = probe(out)["duration"]
    if abs(got - total) > 1:
        log(f"warning: chapters and thumbnail follow the plan; the export is {abs(got - total):.1f} s "
            f"{'longer' if got > total else 'shorter'}")
    log(f"done: {out}  ({got:.1f}s)\nshare: {share}")
    return out


def _missing():
    raise CFError("filmcraft-cli not found: install FilmCraft (README 'FilmCraft') or set filmcraft.cli in config.json")


def main():
    import render
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["editable", "build", "export"])
    ap.add_argument("plan")
    ap.add_argument("--format", choices=sorted(render.FORMATS))
    ap.add_argument("--force", action="store_true", help="build: replace a project edited since the last build")
    ap.add_argument("--no-open", action="store_true", help="build: don't open FilmCraft")
    a = ap.parse_args()
    if a.action == "editable":
        print("yes" if editable_for(render.load_plan(a.plan), load_config(), log=lambda m: print(m, file=sys.stderr)) else "no")
    elif a.action == "build":
        build(a.plan, a.format, a.force, not a.no_open)
    else:
        export(a.plan, a.format)


if __name__ == "__main__":
    main_guard(main)
