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

# Default GPU & memory guard; display/graphics/input settings come from private/p5r/config.ini
# unless overridden explicitly via CLI preset or NX_* environment variables.
export NX_GPU="${NX_GPU:-integrated}"
export NX_MEM_LIMIT_GB="${NX_MEM_LIMIT_GB:-4}"

case "${1:-}" in
    launcher|--launcher|--gui|gui)
        shift
        exec python3 "$ROOT/tools/p5r-launcher.py" "$@"
        ;;
    --direct)
        shift
        ;;
    balanced)
        export NX_HANDHELD=1
        export NX_RESOLUTION=1280x720
        export NX_HUD_1080=1
        export NX_FSR=1
        export NX_MALI_LOW_SHADOWS=1
        export NX_MAX_ANISO=4
        export NX_FPS_CAP=30
        shift
        ;;
    docked|1080p|high)
        export NX_HANDHELD=0
        export NX_RESOLUTION=1920x1080
        export NX_HUD_1080=0
        export NX_MALI_LOW_SHADOWS=0
        export NX_MAX_ANISO=8
        shift
        ;;
    60fps)
        export NX_HANDHELD=1
        export NX_RESOLUTION=1280x720
        export NX_HUD_1080=0
        export NX_FSR=1
        export NX_MALI_LOW_SHADOWS=1
        export NX_MAX_ANISO=4
        export NX_FPS_CAP=60
        export NX_GOVERNOR=1
        shift
        ;;
    ultrawide)
        export NX_ULTRAWIDE=1
        shift
        ;;
    light|perf|performance)
        export NX_HANDHELD=1
        export NX_RESOLUTION=1280x720
        export NX_HUD_1080=0
        export NX_FPS_CAP=30
        export NX_NO_CROWD=1
        export NX_DISABLE_BLOOM=1
        export NX_MALI_LOW_SHADOWS=1
        export NX_MAX_ANISO=2
        export NX_LOD_BIAS=0.5
        export NX_P5R_DIST_CULL=1
        export NX_P5R_DIST_SCALE=0.65
        shift
        ;;
esac

cd "$ROOT"
exec "$BIN" "$@"
