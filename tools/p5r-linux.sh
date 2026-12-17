#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)"
BIN="$ROOT/private/p5r/build/p5r"

export NX_DATA_ROOT="${NX_DATA_ROOT:-$ROOT/private/p5r}"
export NX_GAME_NSP="${NX_GAME_NSP:-$HOME/Games/ROMs/Switch/p5r.nsp}"
export NX_KEYS="${NX_KEYS:-$HOME/Games/ROMs/Switch/keys/prod.keys}"
if [ -f "$HOME/Games/ROMs/Switch/keys/title.keys" ]; then
    export NX_TITLE_KEYS="${NX_TITLE_KEYS:-$HOME/Games/ROMs/Switch/keys/title.keys}"
fi

# Sensible defaults for Intel UHD 620 (ThinkPad T480); override via env or presets
export NX_HANDHELD="${NX_HANDHELD:-1}"
export NX_GPU="${NX_GPU:-integrated}"
export NX_FPS_CAP="${NX_FPS_CAP:-30}"
export NX_MEM_LIMIT_GB="${NX_MEM_LIMIT_GB:-4}"

case "${1:-}" in
    docked)
        export NX_HANDHELD=0
        shift
        ;;
    60fps)
        export NX_FPS_CAP=60
        shift
        ;;
    ultrawide)
        export NX_ULTRAWIDE=1
        shift
        ;;
    light)
        export NX_HANDHELD=1
        export NX_FPS_CAP=30
        export NX_P5R_CROWD_NPCS=0
        export NX_P5R_POSTFX=0
        shift
        ;;
esac

cd "$ROOT"
exec "$BIN" "$@"
