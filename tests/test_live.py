"""Self-checks for the live OBS highlight engine. Run: py -3 tests/test_live.py"""
import json
import sys
import tempfile
import time
from datetime import date, datetime, time as dtime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from live.engine import Engine  # noqa: E402
from live.tail import LogTail  # noqa: E402
from markers import hotkey_log  # noqa: E402

# --- LogTail
with tempfile.TemporaryDirectory() as d:
    p = Path(d) / "x.log"
    p.write_text("a\nb\n")
    t = LogTail(p)
    assert t.poll() == []
    with open(p, "a") as f:
        f.write("c\nd\n")
    assert t.poll() == ["c", "d"]
    with open(p, "a") as f:
        f.write("half")
    assert t.poll() == []
    with open(p, "a") as f:
        f.write(" done\n")
    assert t.poll() == ["half done"]
    with open(p, "w") as f:  # truncate + rewrite (log rotation)
        f.write("new1\n")
    assert t.poll() == ["new1"]
    m = LogTail(Path(d) / "later.log")
    assert m.poll() == []
    (Path(d) / "later.log").write_text("x\n")
    assert m.poll() == ["x"]
    p.write_bytes(b"\xff\xfe ok\n")
    LogTail(p).poll()
    with open(p, "ab") as f:
        f.write(b"\xff\xfe ok\n")

# --- Engine
kinds = lambda acts: [a["do"] for a in acts]  # noqa: E731
with tempfile.TemporaryDirectory() as d:
    tmp = Path(d)
    (tmp / "logs").mkdir()
    log = tmp / "logs" / "latest.log"
    log.write_text("[21:00:10] [Render thread/INFO]: [System] [CHAT] Alex was slain by Player123\n")
    mj = tmp / "markers.jsonl"
    cfg = {"player_name": "Player123",
           "markers": {"minecraft_log": {"log_dirs": [str(tmp / "logs")], "include_chat": True},
                       "hotkey_log": {"file": str(mj)}},
           "live": {"save_types": ["kill", "death", "achievement", "manual"], "post_roll": 3, "min_gap": 8, "poll_ms": 500}}
    clock = [datetime.combine(date.today(), dtime(21, 0, 20)).timestamp()]
    first = clock[0]
    eng = Engine(cfg, game="Minecraft", now=lambda: clock[0])

    def say(text):
        stamp = time.strftime("%H:%M:%S", time.localtime(clock[0]))
        with open(log, "a") as f:
            f.write(f"[{stamp}] [Render thread/INFO]: {text}\n")

    assert eng.tick() == []  # the old line is not replayed

    # 1. single kill: marker + chapter now, save after post_roll
    say("[System] [CHAT] Steve was slain by Player123")
    acts = eng.tick()
    assert kinds(acts) == ["marker", "chapter"], acts
    ev = acts[0]["event"]
    assert (ev["type"], ev["label"], ev["source"]) == ("kill", "killed Steve", "obs_live:minecraft"), ev
    assert acts[1]["name"] == "Kill: killed Steve", acts[1]
    clock[0] += 2.9
    assert "save" not in kinds(eng.tick())
    clock[0] += 0.2
    saves = [a for a in eng.tick() if a["do"] == "save"]
    assert len(saves) == 1 and saves[0]["label"] == "Kill", saves

    # 2. three kills in one window merge into one save
    clock[0] += 60
    n = 0
    for i in range(3):
        say("[System] [CHAT] Steve was slain by Player123")
        n += kinds(eng.tick()).count("marker")
        if i < 2:
            clock[0] += 2
    assert n == 3
    clock[0] += 3.1
    saves = [a for a in eng.tick() if a["do"] == "save"]
    assert len(saves) == 1 and saves[0]["label"] == "Kill x3" and len(saves[0]["events"]) == 3, saves

    # 3. chat is marked but never saved
    clock[0] += 60
    say("[Not Secure] [CHAT] <Steve> hi")
    acts = eng.tick()
    assert acts and acts[0]["do"] == "marker" and acts[0]["event"]["type"] == "chat", acts
    clock[0] += 10
    assert "save" not in kinds(eng.tick())

    # 4. hotkey mark
    clock[0] += 60
    acts = eng.mark("manual", "clutch", "obs_live:hotkey")
    assert kinds(acts) == ["marker", "chapter"] and acts[1]["name"] == "Manual: clutch", acts
    clock[0] += 3.1
    saves = [a for a in eng.tick() if a["do"] == "save"]
    assert len(saves) == 1 and saves[0]["label"] == "Manual", saves
    ls = clock[0]  # last save; min_gap 8
    clock[0] += 2  # inside min_gap after a save: deferred (not dropped); save=False is markers only
    eng.mark("manual", "again", "obs_live:hotkey")
    eng.mark("manual", "mark only", "obs_live:hotkey", save=False)
    clock[0] = ls + 7.9
    assert "save" not in kinds(eng.tick())
    clock[0] = ls + 8.1
    saves = [a for a in eng.tick() if a["do"] == "save"]
    assert len(saves) == 1 and [e["label"] for e in saves[0]["events"]] == ["again"], saves

    # 5. other game: no minecraft_log in its profile
    clock[0] += 60
    other = Engine(cfg, game="Rust", now=lambda: clock[0])
    say("[System] [CHAT] Steve was slain by Player123")
    assert other.tick() == []
    assert kinds(other.mark("manual", "x", "obs_live:hotkey")) == ["marker", "chapter"]

    # 5b. burst cap: a long run of kills still saves within MAX_SPAN (15 s) of the first
    eng.tick()  # drain step 5's kill line (eng tails the same log) and let its save fire
    clock[0] += 60
    eng.tick()
    t0, markers, saves = clock[0], 0, []
    for i in range(15):
        say("[System] [CHAT] Steve was slain by Player123")
        acts = eng.tick()
        markers += kinds(acts).count("marker")
        saves += [(clock[0], a) for a in acts if a["do"] == "save"]
        clock[0] += 2.5
    assert markers == 15, markers
    assert saves and saves[0][0] <= t0 + 15, (t0, saves[:1])
    for _ in range(40):  # drain the deferred rest
        clock[0] += 1
        saves += [(clock[0], a) for a in eng.tick() if a["do"] == "save"]
    assert len(saves) >= 2 and sum(len(a["events"]) for _, a in saves) == 15, saves

    # 6. round trip through markers.jsonl
    for line in mj.read_text().splitlines():
        json.loads(line)
    got = hotkey_log.collect({"start": first - 100, "duration": 10_000}, cfg, {})
    assert {"kill", "chat", "manual"} <= {m["type"] for m in got}, got
    assert all(m["source"] == "obs_live:minecraft" for m in got if m["type"] == "kill"), got

print("live: all checks passed")
