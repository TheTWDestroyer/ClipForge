"""Build an editable FilmCraft project from an edit plan, and export the final video from it.

FilmCraft's headless engine (`filmcraft-cli mcp`, MCP over stdio) runs a list of command steps; each step can use
ids returned by earlier ones as {"$": "<step name>.<path>"}.
"""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cf import CFError  # noqa: E402


class Session:
    """One headless FilmCraft engine; state (project, ids) lives as long as the process."""

    def __init__(self, cli):
        self.cli, self.n = cli, 0

    def __enter__(self):
        self.p = subprocess.Popen([str(self.cli), "mcp"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, text=True, encoding="utf-8")
        self._rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                 "clientInfo": {"name": "clipforge", "version": "1"}})
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
        self.p.stdin.flush()
        return self

    def __exit__(self, *exc):
        self.p.stdin.close()
        try:
            self.p.wait(10)
        except subprocess.TimeoutExpired:
            self.p.kill()

    def _rpc(self, method, params):
        self.n += 1
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params}) + "\n")
        self.p.stdin.flush()
        while True:
            line = self.p.stdout.readline()
            if not line:
                raise CFError(f"FilmCraft stopped while running {method} (exit code {self.p.poll()})")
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
