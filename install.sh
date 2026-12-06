#!/bin/sh
# ClipForge installer for macOS / Linux. Safe to run again: finished steps are skipped.
#   sh install.sh
ROOT=$(cd "$(dirname "$0")" && pwd)
VOICE=en_US-ryan-high
VOICES="$HOME/.clipforge/voices"
VENV="$HOME/.clipforge/venv"
PY=python3

ok()   { printf '\033[32m[ok]\033[0m   %s\n' "$1"; }
skip() { printf '\033[90m[skip]\033[0m %s\n' "$1"; }
warn() { printf '\033[33m[warn]\033[0m %s\n' "$1"; }
has()  { command -v "$1" >/dev/null 2>&1; }

# the package manager this system has, as "<install command>"
if has brew; then PKG="brew install"
elif has apt-get; then PKG="sudo apt-get install -y"
elif has dnf; then PKG="sudo dnf install -y"
elif has pacman; then PKG="sudo pacman -S --noconfirm"
else PKG=""
fi
pkg_install() {  # pkg_install <package>
    if [ -z "$PKG" ]; then warn "no brew/apt-get/dnf/pacman found: install $1 by hand"; return 1; fi
    echo "       $PKG $1"
    $PKG "$1"
}
py_ok() { has "$PY" && "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' 2>/dev/null; }

# 1. Python
if py_ok; then skip "Python 3.9+ already installed"
else
    case "$PKG" in brew*|*pacman*) pkg_install python ;; *) pkg_install python3 ;; esac
    if py_ok; then ok "Python installed"; else warn "Python 3.9+ still missing: https://www.python.org/downloads/"; fi
fi

# 2. ffmpeg
if has ffmpeg; then skip "ffmpeg already installed"
else
    pkg_install ffmpeg
    if has ffmpeg; then ok "ffmpeg installed"; else warn "ffmpeg still missing: https://ffmpeg.org/download.html"; fi
fi

if py_ok; then
    # 3. Optional Python packages (a venv when the system Python refuses --user installs)
    [ -x "$VENV/bin/python" ] && PY="$VENV/bin/python"
    if "$PY" -c 'import piper, edge_tts, faster_whisper, cv2, numpy, opentimelineio' 2>/dev/null; then
        skip "Python packages already installed"
    else
        if [ "$PY" = python3 ]; then
            out=$("$PY" -m pip install --user -r "$ROOT/requirements.txt" 2>&1); rc=$?
            echo "$out" | tail -n 5
            if [ $rc -ne 0 ] && echo "$out" | grep -q externally-managed-environment; then
                echo "       this Python is managed by your system: using a venv in $VENV"
                python3 -m venv "$VENV" && PY="$VENV/bin/python"
                "$PY" -m pip install -r "$ROOT/requirements.txt"; rc=$?
            fi
        else
            "$PY" -m pip install -r "$ROOT/requirements.txt"; rc=$?
        fi
        if [ $rc -eq 0 ]; then ok "Python packages installed"
        else warn "some Python packages failed: narration/transcripts may be unavailable (core still works)"; fi
        [ "$PY" != python3 ] && warn "run ClipForge scripts with $PY (the venv) to use these packages"
    fi

    # 4. Piper voice
    if [ -f "$VOICES/$VOICE.onnx" ]; then skip "voice $VOICE already downloaded"
    else
        mod=$("$PY" -c "import importlib.util as u; print('piper_tts' if u.find_spec('piper_tts') else 'piper')")
        if "$PY" -m "$mod.download_voices" --download-dir "$VOICES" "$VOICE"; then ok "voice $VOICE downloaded"
        else warn "voice download failed: narration falls back to online voices"; fi
    fi

    # 5. Config (an existing config.json is kept: --write-config would overwrite its detected folders)
    if [ -f "$ROOT/config.json" ]; then skip "config.json exists"; "$PY" "$ROOT/scripts/setup_check.py"
    else "$PY" "$ROOT/scripts/setup_check.py" --write-config && ok "config.json written"; fi
fi

# Fonts: Linux needs DejaVu for the fallback title/body/symbol fonts
if [ "$(uname)" = Linux ] && ! ls /usr/share/fonts/*/dejavu* /usr/share/fonts/*/*/DejaVu* >/dev/null 2>&1 \
   && ! { has fc-list && fc-list | grep -qi dejavu; }; then
    warn "no DejaVu fonts found: install fonts-dejavu-core (Debian/Ubuntu) or dejavu-sans-fonts (Fedora)"
fi

# 6. Plugin
printf '\nIn Claude Code, run:\n  /plugin marketplace add %s\n  /plugin install clipforge@clipforge-local\n\n' "$ROOT"
if ! py_ok || ! has ffmpeg; then warn "Python or ffmpeg is missing: fix the warnings above and run this again."; exit 1; fi
exit 0
