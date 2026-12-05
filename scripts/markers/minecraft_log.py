"""Minecraft client logs -> death / kill / achievement (/ chat) markers.

Reads latest.log and *.log.gz in config markers.minecraft_log.log_dirs (vanilla, CurseForge, Prism, Modrinth...).
Lines look like "[20:17:05] [Render thread/INFO]: [System] [CHAT] Steve was slain by Zombie".
Log times are local wall-clock with no date: the date comes from the file (gz name YYYY-MM-DD-n, latest.log
modified time) and rolls over at midnight. The player name comes from "Setting user: NAME" in each log,
else config player_name. Profiles add server-specific rules in marker_rules.log_regex.
"""
import gzip
import re
from datetime import datetime, timedelta
from pathlib import Path

from cf import globbed
from . import mk

# Every vanilla (1.20/1.21) English death message, as the text after the victim's name.
DEATHS = [
    "was shot by", "was pummeled by", "was pricked to death", "walked into a cactus", "was roasted in dragon's breath",
    "drowned", "died from dehydration", "was killed by even more magic", "blew up", "was blown up by",
    "hit the ground too hard", "was squashed by a falling anvil", "was squashed by a falling block",
    "was skewered by a falling stalactite", "was fireballed by", "went off with a bang", "experienced kinetic energy",
    "froze to death", "was frozen to death by", "died", "was killed", "discovered the floor was lava",
    "walked into the danger zone due to", "was killed by", "was killed by magic", "was impaled on a stalagmite",
    "was obliterated by a sonically-charged shriek", "went up in flames", "walked into fire", "burned to death",
    "was burned to a crisp", "was struck by lightning", "tried to swim in lava", "suffocated in a wall",
    "was squished too much", "was squashed by", "left the confines of this world", "was poked to death by a sweet berry bush",
    "was slain by", "starved to death", "was stung to death", "was impaled by", "was skewered by", "fell out of the world",
    "didn't want to live in the same world as", "withered away", "was shot by a skull from", "was doomed to fall",
    "fell from a high place", "fell off a ladder", "fell off some vines", "fell off some weeping vines",
    "fell off some twisting vines", "fell off scaffolding", "fell while climbing", "fell too far and was finished by",
    "was pummeled", "was blasted by", "was smashed by", "was stung to death by", "was obliterated by",
]
DEATH_RE = re.compile(r"^(?P<victim>[A-Za-z0-9_]{3,16}) (?P<msg>(?:" + "|".join(
    re.escape(d) for d in sorted(DEATHS, key=len, reverse=True)) + r")\b.*)$")
KILLER_RE = re.compile(r"(?:by|while fighting|whilst fighting|escape|same world as|finished by|trying to hurt) "
                       r"(?:an? |the )?(?P<killer>[A-Za-z0-9_]{3,16})(?: using .*)?\.?$")
ADV_RE = re.compile(r"^(?P<who>[A-Za-z0-9_]{3,16}) has (?:made the advancement|completed the challenge|reached the goal) \[(?P<adv>.+)\]")
CHAT_RE = re.compile(r"^<(?P<who>[A-Za-z0-9_]{3,16})> (?P<msg>.+)$")
LINE_RE = re.compile(r"^\[(?:(?P<date>\d{2}[A-Za-z]{3}\d{4}) )?(?P<h>\d{2}):(?P<m>\d{2}):(?P<s>\d{2})(?:\.\d+)?\]")
USER_RE = re.compile(r"Setting user: ([A-Za-z0-9_]{3,16})")
COLOR = re.compile(r"§.")


def read_lines(f):
    if f.suffix == ".gz":
        with gzip.open(f, "rt", encoding="utf-8", errors="replace") as fh:
            return fh.read().splitlines()
    return f.read_text(encoding="utf-8", errors="replace").splitlines()


def end_date(f):
    """Date of the log's last line: gz files are named YYYY-MM-DD-n (date written), latest.log uses its mtime."""
    m = re.match(r"(\d{4}-\d{2}-\d{2})-\d+\.log\.gz$", f.name)
    return datetime.strptime(m[1], "%Y-%m-%d").date() if m else datetime.fromtimestamp(f.stat().st_mtime).date()


def parse_log(f):
    """Yield (epoch, chat_text, player) for every chat/system line, with wall-clock time."""
    lines = read_lines(f)
    stamps = [(i, LINE_RE.match(ln)) for i, ln in enumerate(lines)]
    stamps = [(i, m) for i, m in stamps if m]
    if not stamps:
        return
    # count midnight rollovers so the first line gets the right date
    secs = [int(m["h"]) * 3600 + int(m["m"]) * 60 + int(m["s"]) for _, m in stamps]
    rolls = sum(1 for a, b in zip(secs, secs[1:]) if b < a - 12 * 3600)
    day = end_date(f) - timedelta(days=rolls)
    player, prev = None, secs[0]
    for (i, m), sec in zip(stamps, secs):
        if sec < prev - 12 * 3600:
            day += timedelta(days=1)
        prev = sec
        ln = lines[i]
        u = USER_RE.search(ln)
        if u:
            player = u[1]
        if m["date"]:
            day = datetime.strptime(m["date"], "%d%b%Y").date()
        if "[CHAT]" not in ln:
            continue
        text = COLOR.sub("", ln.split("[CHAT]", 1)[1]).strip()
        epoch = datetime.combine(day, datetime.min.time()).timestamp() + sec
        yield epoch, text, player


def classify(text, player, rules, include_chat):
    """(type, label, confidence, priority) or None."""
    for r in rules:
        m = re.search(r["pattern"].replace("{player}", re.escape(player or "")), text)
        if m:
            label = r.get("label", "{0}").format(m[0], *m.groups())
            return r.get("type", "custom"), label, r.get("confidence", 0.9), r.get("priority", 2)
    m = ADV_RE.match(text)
    if m and (not player or m["who"] == player):
        return "achievement", m["adv"], 0.95, 2
    m = DEATH_RE.match(text)
    if m:
        k = KILLER_RE.search(m["msg"])
        killer = k["killer"] if k else None
        if player and m["victim"] == player:
            return "death", text, 0.95, 2
        if player and killer == player:
            return "kill", f"killed {m['victim']}", 0.95, 2
        return None
    m = CHAT_RE.match(text)
    if m and include_chat:
        return "chat", text, 0.9, 1
    return None


def collect(rec, cfg, profile):
    c = cfg.get("markers", {}).get("minecraft_log", {})
    rules = profile.get("marker_rules", {}).get("log_regex", [])
    start, end = rec["start"], rec["start"] + rec["duration"]
    out = []
    for d in globbed(c.get("log_dirs", ["%APPDATA%/.minecraft/logs"])):
        for f in list(d.glob("*.log.gz")) + [d / "latest.log"]:
            if not f.is_file():
                continue
            # skip files that cannot overlap: last line before the recording, or started >2 days after it
            if f.stat().st_mtime < start or end_date(f) > datetime.fromtimestamp(end).date() + timedelta(days=2):
                continue
            for epoch, text, player in parse_log(f):
                if not start <= epoch <= end:
                    continue
                hit = classify(text, player or cfg.get("player_name"), rules, c.get("include_chat", False))
                if hit:
                    typ, label, conf, prio = hit
                    out.append(mk(epoch - start, typ, label, f"minecraft_log:{Path(f).name}", conf, prio))
    return out
