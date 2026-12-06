"""Live highlight engine: turns game log lines and hotkeys into markers, chapters and replay saves.
No OBS imports; obs/clipforge_obs.py executes the actions it returns."""
import json
import time
from datetime import datetime

from cf import globbed, load_profile, profile_for
from markers import TYPES
from markers import minecraft_log as mc
from markers.hotkey_log import log_file

from .tail import LogTail

LIVE = {"auto_replay_buffer": True, "stop_on_unhook": False, "save_types": ["kill", "death", "achievement", "manual"],
        "post_roll": 3, "min_gap": 8, "poll_ms": 500}
MAX_SPAN = 15  # shortcut: keeps a burst's first event inside OBS's default 20 s replay buffer; make it a setting if users shorten the buffer


class Engine:
    def __init__(self, cfg, game="", now=time.time):
        self.cfg, self.now = cfg, now
        self.file = log_file(cfg)
        self.player = cfg.get("player_name") or None
        self.pending, self.due, self.last_save = [], None, float("-inf")
        self.set_game(game)

    def live(self):
        return {**LIVE, **self.cfg.get("live", {})}

    def set_game(self, game):
        self.game = game
        prof = load_profile(profile_for(game, self.cfg))
        self.rules = prof.get("marker_rules", {}).get("log_regex", [])
        self.logs = "minecraft_log" in prof.get("marker_sources", [])
        self.tail, self.checked = None, float("-inf")
        self._pick_log()

    def _pick_log(self):
        """Tail the newest latest.log; re-checked every 30 s so switching launchers works."""
        if not self.logs or self.now() - self.checked < 30:
            return
        self.checked = self.now()
        dirs = globbed(self.cfg.get("markers", {}).get("minecraft_log", {}).get("log_dirs", ["%APPDATA%/.minecraft/logs"]))
        logs = [d / "latest.log" for d in dirs if (d / "latest.log").is_file()]
        if logs:
            f = max(logs, key=lambda p: p.stat().st_mtime)
            if not self.tail or self.tail.path != f:
                self.tail = LogTail(f)
                self.tail.poll()  # start at end-of-file: no duplicates after a script reload

    def tick(self):
        self._pick_log()
        acts = []
        include_chat = self.cfg.get("markers", {}).get("minecraft_log", {}).get("include_chat", False)
        for ln in self.tail.poll() if self.tail else []:
            u = mc.USER_RE.search(ln)
            if u:
                self.player = u[1]
            m = mc.LINE_RE.match(ln)
            if not m or "[CHAT]" not in ln:
                continue
            text = mc.COLOR.sub("", ln.split("[CHAT]", 1)[1]).strip()
            hit = mc.classify(text, self.player, self.rules, include_chat)
            if hit:
                typ, label, conf, prio = hit
                acts += self._event(self._stamp(m), typ, label, "obs_live:minecraft", conf, prio)
        if self.due is not None and self.now() >= self.due:
            acts.append(self._save())
        return acts

    def mark(self, type, label, source, save=True):
        return self._event(self.now(), type, label, source, save=save)

    def _stamp(self, m):
        """The line's [HH:MM:SS] today; if it is more than 5 s off, the line was just written: use now."""
        now = self.now()
        t = datetime.fromtimestamp(now).replace(hour=int(m["h"]), minute=int(m["m"]), second=int(m["s"]),
                                                microsecond=0).timestamp()
        return t if abs(t - now) <= 5 else now

    def _event(self, t, type, label, source, confidence=1.0, priority=None, save=True):
        type = type if type in TYPES else "custom"
        e = {"t": round(t, 2), "type": type, "label": label, "source": source, "confidence": confidence,
             "priority": priority or (3 if type == "manual" else 2), "game": self.game}
        self.file.parent.mkdir(parents=True, exist_ok=True)
        with open(self.file, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(e) + "\n")
        live = self.live()
        if save and type in live["save_types"]:
            self.pending.append(e)
            gap = self.last_save + live["min_gap"]  # defer, never drop, events that come too soon after a save
            self.due = min(max(self.due or 0, t + live["post_roll"], gap), max(self.pending[0]["t"] + MAX_SPAN, gap))
        return [{"do": "marker", "event": e}, {"do": "chapter", "name": f"{type.capitalize()}: {label}"}]

    def _save(self):
        ev, self.pending, self.due, self.last_save = self.pending, [], None, self.now()
        top = max(ev, key=lambda e: e["priority"])["type"]
        n = sum(e["type"] == top for e in ev)
        return {"do": "save", "label": top.capitalize() + (f" x{n}" if n > 1 else ""), "events": ev}
