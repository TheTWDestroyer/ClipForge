"""Manual markers from a hotkey while you play.

Run in a terminal before playing (Windows, stdlib only):
  py -3 scripts/markers/hotkey_log.py            # F9 = marker, F10 = marker + typed tag (keys from config.json)
Each press appends {"t": epoch, "type": "manual", "label": ...} to markers.hotkey_log.file (~/.clipforge/markers.jsonl)
and beeps. Ctrl+C to stop. collect() turns entries inside a recording into must-include 'manual' markers.
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cf import CFError, expand, load_config  # noqa: E402
from markers import TYPES, in_window, mk  # noqa: E402


def log_file(cfg):
    return expand(cfg.get("markers", {}).get("hotkey_log", {}).get("file", "~/.clipforge/markers.jsonl"))


def collect(rec, cfg, profile):
    f = log_file(cfg)
    out = []
    if f.is_file():
        for line in f.read_text(encoding="utf-8").splitlines():
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            t = in_window(rec, e["t"])
            if t is not None:
                typ = e.get("type") or "manual"
                typ = typ if typ in TYPES else "custom"
                out.append(mk(t, typ, e.get("label") or "hotkey marker", e.get("source") or "hotkey_log",
                              e.get("confidence", 1.0), e.get("priority") or (3 if typ == "manual" else 2)))
    return out


def vk(name):
    """'F9' -> virtual-key code; single letters/digits too."""
    name = name.upper()
    if name.startswith("F") and name[1:].isdigit():
        return 0x6F + int(name[1:])
    if len(name) == 1:
        return ord(name)
    raise SystemExit(f"unsupported hotkey {name!r}: use F1-F24 or a letter/digit")


def listen():
    if sys.platform != "win32":
        raise CFError("Hotkey markers need Windows for now. On macOS/Linux use OBS chapter markers or Steam's marker key instead.")
    import ctypes
    import ctypes.wintypes as wt
    import winsound
    cfg = load_config()
    c = cfg.get("markers", {}).get("hotkey_log", {})
    keys = {1: c.get("marker_key", "F9"), 2: c.get("tag_key", "F10")}
    user32 = ctypes.windll.user32
    for i, k in keys.items():
        if not user32.RegisterHotKey(None, i, 0x4000, vk(k)):  # MOD_NOREPEAT
            raise SystemExit(f"could not register {k}: another app (OBS? NVIDIA?) already uses it; change it in config.json")
    f = log_file(cfg)
    f.parent.mkdir(parents=True, exist_ok=True)
    print(f"logging markers to {f}\n  {keys[1]} = marker, {keys[2]} = marker + tag.  Ctrl+C to stop.")
    msg = wt.MSG()
    try:
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            if msg.message != 0x0312:  # WM_HOTKEY
                continue
            t, label = time.time(), None
            if msg.wParam == 2:
                import tkinter as tk
                from tkinter import simpledialog
                root = tk.Tk()
                root.withdraw()
                root.attributes("-topmost", True)
                label = simpledialog.askstring("ClipForge", "Tag for this moment:", parent=root)
                root.destroy()
            with open(f, "a", encoding="utf-8") as fh:
                fh.write(json.dumps({"t": round(t, 2), "type": "manual", "label": label}) + "\n")
            winsound.Beep(1200, 80)
            print(f"{time.strftime('%H:%M:%S', time.localtime(t))}  marker{': ' + label if label else ''}")
    except KeyboardInterrupt:
        pass
    finally:
        for i in keys:
            user32.UnregisterHotKey(None, i)


if __name__ == "__main__":
    listen()
