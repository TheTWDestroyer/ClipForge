"""Self-checks for obs/clipforge_obs.py with a fake obspython. Run: py -3 tests/test_obs_script.py"""
import contextlib
import importlib.util
import io
import json
import os
import sys
import tempfile
import time
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

state = {"replay_active": True, "recording": True, "chapters": [], "saves": 0, "starts": 0, "stops": 0,
         "last_replay": "", "timers": [], "event_cbs": [], "hotkey_cbs": {}, "signals": {}, "raise_active": False}


class Src:
    pass


def active():
    if state["raise_active"]:
        state["raise_active"] = False
        raise RuntimeError("boom")
    return state["replay_active"]


def _inc(k):
    state[k] += 1


def _hk(name, desc, cb):
    state["hotkey_cbs"][name] = cb
    return name


fake = types.ModuleType("obspython")
fake.OBS_FRONTEND_EVENT_REPLAY_BUFFER_SAVED, fake.OBS_FRONTEND_EVENT_SCENE_CHANGED = 1, 2
fake.OBS_TEXT_DEFAULT = 0
for n in ("default_bool", "default_int"):
    setattr(fake, f"obs_data_set_{n}", lambda s, k, v: s.setdefault(k, v))
fake.obs_data_get_bool = lambda s, k: bool(s.get(k, False))
fake.obs_data_get_int = lambda s, k: int(s.get(k, 0))
fake.obs_data_get_string = lambda s, k: s.get(k, "")
fake.obs_data_get_array = lambda s, k: None
fake.obs_data_array_release = lambda a: None
fake.obs_hotkey_register_frontend = _hk
fake.obs_hotkey_load = fake.obs_data_set_array = lambda *a: None
fake.obs_hotkey_save = lambda h: None
fake.obs_enum_sources = lambda: [Src()]
fake.obs_source_get_name = lambda s: "Game Capture"
fake.obs_source_get_unversioned_id = lambda s: "game_capture"
fake.obs_source_get_signal_handler = lambda s: "sh"
fake.source_list_release = lambda s: None
fake.signal_handler_connect = lambda sh, sig, cb: state["signals"].__setitem__(sig, cb)
fake.calldata_string = lambda cd, k: cd[k]
fake.obs_frontend_add_event_callback = state["event_cbs"].append
fake.timer_add = lambda fn, ms: state["timers"].append(fn)
fake.timer_remove = lambda fn: None
fake.obs_frontend_recording_active = lambda: state["recording"]
fake.obs_frontend_recording_add_chapter = state["chapters"].append
fake.obs_frontend_replay_buffer_active = active
fake.obs_frontend_replay_buffer_save = lambda: _inc("saves")
fake.obs_frontend_replay_buffer_start = lambda: _inc("starts")
fake.obs_frontend_replay_buffer_stop = lambda: _inc("stops")
fake.obs_frontend_get_last_replay = lambda: state["last_replay"]
sys.modules["obspython"] = fake

with tempfile.TemporaryDirectory() as d:
    tmp = Path(d)
    (tmp / "logs").mkdir()
    log = tmp / "logs" / "latest.log"
    log.write_text("[21:00:10] [Render thread/INFO]: old\n")
    mj = tmp / "markers.jsonl"
    cfgf = tmp / "config.json"
    cfgf.write_text(json.dumps({
        "player_name": "Player123",
        "markers": {"minecraft_log": {"log_dirs": [str(tmp / "logs")]}, "hotkey_log": {"file": str(mj)}},
        "live": {"post_roll": 0, "min_gap": 0, "poll_ms": 500, "save_types": ["kill", "death", "achievement", "manual"],
                 "auto_replay_buffer": True, "stop_on_unhook": True}}))
    os.environ["CLIPFORGE_CONFIG"] = str(cfgf)

    spec = importlib.util.spec_from_file_location("clipforge_obs", ROOT / "obs" / "clipforge_obs.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    settings = {}
    mod.script_defaults(settings)
    mod.script_load(settings)
    mod.script_update(settings)
    tick = state["timers"][0]
    eng = mod.S["engine"]
    on_event = state["event_cbs"][0]
    assert "hooked" in state["signals"] and "unhooked" in state["signals"]

    def run_tick():
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            tick()
        return out.getvalue()

    # 1. hooked -> game set, replay buffer started
    state["replay_active"] = False
    state["signals"]["hooked"]({"title": "Minecraft* 1.21.1 - Singleplayer", "executable": "javaw.exe"})
    run_tick()
    assert eng.game == "Minecraft 1.21.1", eng.game
    assert state["starts"] == 1
    state["replay_active"] = True

    # 2. death line -> chapter + one save
    with open(log, "a") as f:
        f.write(f"[{time.strftime('%H:%M:%S')}] [Render thread/INFO]: [System] [CHAT] Player123 fell from a high place\n")
    run_tick()
    assert state["chapters"] == ["Death: Player123 fell from a high place"], state["chapters"]
    assert state["saves"] == 1

    # 3. saved event -> rename; collision -> (2)
    rp = tmp / "Replay 2026-12-01 21-00-30.mp4"
    rp.write_bytes(b"a")
    state["last_replay"] = str(rp)
    on_event(fake.OBS_FRONTEND_EVENT_REPLAY_BUFFER_SAVED)
    run_tick()
    first = tmp / "Replay 2026-12-01 21-00-30 Minecraft 1.21.1 - Death.mp4"
    assert first.is_file() and not rp.exists()
    rp.write_bytes(b"b")
    mod.S["labels"].append("Death")
    on_event(fake.OBS_FRONTEND_EVENT_REPLAY_BUFFER_SAVED)
    run_tick()
    assert (tmp / "Replay 2026-12-01 21-00-30 Minecraft 1.21.1 - Death (2).mp4").read_bytes() == b"b"
    assert first.read_bytes() == b"a" and not rp.exists()

    # 4. save hotkey saves; mark hotkey writes marker only
    saves = state["saves"]
    state["hotkey_cbs"]["clipforge_save"](True)
    run_tick()
    assert state["saves"] == saves + 1
    lines = len(mj.read_text().splitlines())
    state["hotkey_cbs"]["clipforge_mark"](True)
    run_tick()
    assert state["saves"] == saves + 1
    assert len(mj.read_text().splitlines()) == lines + 1
    assert "marked moment" in mj.read_text().splitlines()[-1]

    # 5. replay buffer off + save due -> no save, message, no exception
    saves, state["replay_active"] = state["saves"], False
    state["hotkey_cbs"]["clipforge_save"](True)
    out = run_tick()
    assert state["saves"] == saves and "replay buffer off" in out, out
    state["replay_active"] = True

    # 6. recording off -> no chapter
    state["recording"], n = False, len(state["chapters"])
    state["hotkey_cbs"]["clipforge_mark"](True)
    run_tick()
    assert len(state["chapters"]) == n
    state["recording"] = True

    # 7. raising callback is swallowed and reported
    state["raise_active"] = True
    state["hotkey_cbs"]["clipforge_save"](True)
    out = run_tick()
    assert "ClipForge:" in out, out
    state["raise_active"] = False
    mod.S["queue"].clear()

    # 8. unhooked -> replay buffer stopped
    state["signals"]["unhooked"]({})
    run_tick()
    assert state["stops"] == 1

    # 9. game override from settings
    settings["game"] = "Rust"
    mod.script_update(settings)
    assert eng.game == "Rust"

print("obs script: all checks passed")
