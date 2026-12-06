"""ClipForge highlights for OBS: replay buffer on while you play, auto-saved clips on game events and hotkeys,
chapter markers on the recording, typed markers in ~/.clipforge/markers.jsonl.
Install: Tools > Scripts > Python Settings (your Python 3 folder), then + this file. See obs/README.md."""
import os
import re
import sys
import time
from pathlib import Path

import obspython as obs

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from cf import load_config  # noqa: E402
from live.engine import LIVE, Engine  # noqa: E402

SAVE_CHOICES = ("kill", "death", "achievement", "manual", "chat", "custom")
LABEL_TTL = 10  # s a save's label waits for its REPLAY_BUFFER_SAVED event
HOTKEYS = {"clipforge_mark": "ClipForge: mark moment", "clipforge_save": "ClipForge: save highlight"}
S = {"engine": None, "override": "", "queue": [], "labels": [], "renames": [], "connected": set(), "hotkeys": {}}


def has(name):
    return hasattr(obs, name)


def safe(fn):
    """An exception inside an OBS callback must never propagate."""
    def wrap(*a):
        try:
            return fn(*a)
        except Exception as e:  # noqa: BLE001
            print(f"ClipForge: {fn.__name__} failed: {type(e).__name__}: {e}")
    wrap.__name__ = fn.__name__
    return wrap


def clean(s):
    return re.sub(r'[\\/:*?"<>|]+', "", s).strip()[:40]


# hook/hotkey signals arrive on OBS worker threads: queue them, handle them in tick()
@safe
def on_hooked(cd):
    title, exe = obs.calldata_string(cd, "title") or "", obs.calldata_string(cd, "executable") or ""
    S["queue"].append(("hooked", clean(title.split(" - ")[0]) or Path(exe).stem))


@safe
def on_unhooked(cd):
    S["queue"].append(("unhooked", ""))


def hotkey(name):
    @safe
    def cb(pressed):
        if pressed:
            S["queue"].append((name, ""))
    return cb


@safe
def connect_sources():
    if not has("signal_handler_connect"):
        return
    srcs = obs.obs_enum_sources()
    for s in srcs or []:
        uid = obs.obs_source_get_uuid(s)
        if obs.obs_source_get_unversioned_id(s) == "game_capture" and uid not in S["connected"]:
            sh = obs.obs_source_get_signal_handler(s)
            obs.signal_handler_connect(sh, "hooked", on_hooked)
            obs.signal_handler_connect(sh, "unhooked", on_unhooked)
            S["connected"].add(uid)
            # already hooked (script reload, OBS started after the game): no signal will come, so ask
            cd = obs.calldata_create()
            if obs.proc_handler_call(obs.obs_source_get_proc_handler(s), "get_hooked", cd) and obs.calldata_bool(cd, "hooked"):
                on_hooked(cd)
            obs.calldata_destroy(cd)
    obs.source_list_release(srcs)


@safe
def on_event(event):
    if event == obs.OBS_FRONTEND_EVENT_REPLAY_BUFFER_SAVED:
        # a save that never produced this event leaves its label behind: drop it, don't shift it onto this clip
        while S["labels"] and time.time() - S["labels"][0][1] > LABEL_TTL:
            S["labels"].pop(0)
        if not S["labels"]:
            return
        path = Path(obs.obs_frontend_get_last_replay())
        label = S["labels"].pop(0)[0]
        # keep OBS's "Replay <save time>" stem: ClipForge derives the clip start from it
        S["renames"].append((path, f"{path.stem} {clean(S['engine'].game) or 'Game'} - {clean(label)}", time.time() + 2))
    elif event == obs.OBS_FRONTEND_EVENT_SCENE_CHANGED:
        connect_sources()


def rename(src, stem):
    dst, n = src.with_name(stem + src.suffix), 2
    while dst.exists():  # never overwrite
        dst, n = src.with_name(f"{stem} ({n}){src.suffix}"), n + 1
    os.rename(src, dst)
    print(f"ClipForge: saved {dst.name}")


def run(a):
    if a["do"] == "chapter":
        if has("obs_frontend_recording_add_chapter") and obs.obs_frontend_recording_active():
            obs.obs_frontend_recording_add_chapter(a["name"])
    elif a["do"] == "save":
        if obs.obs_frontend_replay_buffer_active():
            S["labels"].append((a["label"], time.time()))
            obs.obs_frontend_replay_buffer_save()
        else:
            print("ClipForge: replay buffer off: marker kept, no clip saved")


@safe
def tick():
    eng, live = S["engine"], S["engine"].live()
    acts = []
    while S["queue"]:
        what, arg = S["queue"].pop(0)
        if what == "hooked":
            eng.set_game(S["override"] or arg)
            print(f"ClipForge: game {eng.game!r}")
            if live["auto_replay_buffer"] and not obs.obs_frontend_replay_buffer_active():
                obs.obs_frontend_replay_buffer_start()
        elif what == "unhooked":
            if live["stop_on_unhook"] and obs.obs_frontend_replay_buffer_active():
                obs.obs_frontend_replay_buffer_stop()
        elif what == "clipforge_mark":
            acts += eng.mark("manual", "marked moment", "obs_live:hotkey", save=False)
        elif what == "clipforge_save":
            acts += eng.mark("manual", "saved highlight", "obs_live:hotkey")
    for a in acts + eng.tick():
        run(a)
    for r in list(S["renames"]):
        src, stem, deadline = r
        try:
            rename(src, stem)
            S["renames"].remove(r)
        except OSError as e:
            if time.time() > deadline:  # still locked after 2 s: keep OBS's name
                S["renames"].remove(r)
                print(f"ClipForge: could not rename {src.name}: {e}")


def script_description():
    return ("<b>ClipForge highlights</b><br>Keeps the replay buffer on while a game is hooked, saves a named clip "
            "a few seconds after kills, deaths, advancements and your hotkey, and marks the recording.<br>"
            "Hotkeys: Settings > Hotkeys > ClipForge.")


def script_defaults(settings):
    live = {**LIVE, **load_config().get("live", {})}
    obs.obs_data_set_default_bool(settings, "auto_replay_buffer", live["auto_replay_buffer"])
    obs.obs_data_set_default_bool(settings, "stop_on_unhook", live["stop_on_unhook"])
    obs.obs_data_set_default_int(settings, "post_roll", live["post_roll"])
    obs.obs_data_set_default_int(settings, "min_gap", live["min_gap"])
    for t in SAVE_CHOICES:
        obs.obs_data_set_default_bool(settings, f"save_{t}", t in live["save_types"])


def script_properties():
    p = obs.obs_properties_create()
    obs.obs_properties_add_bool(p, "auto_replay_buffer", "Start replay buffer when a game is captured")
    obs.obs_properties_add_bool(p, "stop_on_unhook", "Stop replay buffer when the game closes")
    obs.obs_properties_add_int(p, "post_roll", "Seconds after the event to save", 0, 30, 1)
    obs.obs_properties_add_int(p, "min_gap", "Min seconds between saved clips", 0, 120, 1)
    for t in SAVE_CHOICES:
        obs.obs_properties_add_bool(p, f"save_{t}", f"Save a clip on {t}")
    obs.obs_properties_add_text(p, "game", "Game (blank = from game capture)", obs.OBS_TEXT_DEFAULT)
    return p


@safe
def script_update(settings):
    eng = S["engine"]
    if not eng:
        return
    # in memory only: config.json is never written from OBS
    eng.cfg["live"] = {**eng.live(), "auto_replay_buffer": obs.obs_data_get_bool(settings, "auto_replay_buffer"),
                       "stop_on_unhook": obs.obs_data_get_bool(settings, "stop_on_unhook"),
                       "post_roll": obs.obs_data_get_int(settings, "post_roll"),
                       "min_gap": obs.obs_data_get_int(settings, "min_gap"),
                       "save_types": [t for t in SAVE_CHOICES if obs.obs_data_get_bool(settings, f"save_{t}")]}
    override = obs.obs_data_get_string(settings, "game").strip()
    if override != S["override"]:
        S["override"] = override
        eng.set_game(override)


@safe
def script_load(settings):
    missing = [n for n in ("obs_frontend_recording_add_chapter", "signal_handler_connect",
                           "obs_frontend_get_last_replay") if not has(n)]
    if missing:
        print(f"ClipForge: this OBS lacks {', '.join(missing)}; those features are off (needs OBS 30.2+)")
    S["engine"] = Engine(load_config(), game=obs.obs_data_get_string(settings, "game").strip())
    for name, desc in HOTKEYS.items():
        hid = obs.obs_hotkey_register_frontend(name, desc, hotkey(name))
        arr = obs.obs_data_get_array(settings, name)
        obs.obs_hotkey_load(hid, arr)
        obs.obs_data_array_release(arr)
        S["hotkeys"][name] = hid
    obs.obs_frontend_add_event_callback(on_event)
    connect_sources()
    obs.timer_add(tick, int(S["engine"].live()["poll_ms"]))
    print(f"ClipForge: loaded, markers -> {S['engine'].file}")


def script_save(settings):
    for name, hid in S["hotkeys"].items():
        arr = obs.obs_hotkey_save(hid)
        obs.obs_data_set_array(settings, name, arr)
        obs.obs_data_array_release(arr)


def script_unload():
    obs.timer_remove(tick)  # obspython drops this script's other callbacks itself
