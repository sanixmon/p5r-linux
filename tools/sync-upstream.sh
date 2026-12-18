#!/usr/bin/env bash
# Safely inspect and optionally merge new upstream commits from Brandon04Gonzalez/p5r-android
# while preserving Linux desktop patches (libvpx VP9, present pass, config.ini, GTK4 launcher).
set -euo pipefail

ROOT="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)"
cd "$ROOT"

if ! git remote get-url upstream >/dev/null 2>&1; then
    echo "Adding upstream remote: https://github.com/Brandon04Gonzalez/p5r-android.git"
    git remote add upstream https://github.com/Brandon04Gonzalez/p5r-android.git
fi

echo "Fetching upstream/main..."
git fetch upstream main

COUNT="$(git rev-list --count HEAD..upstream/main)"
if [ "$COUNT" -eq 0 ]; then
    echo "Already up to date with upstream/main."
    exit 0
fi

echo "=== $COUNT new commit(s) in upstream/main ==="
git log --oneline --no-merges HEAD..upstream/main | head -n 40
echo ""
echo "=== Files touched by upstream that overlap with our Linux patches ==="
OUR_FILES="CMakeLists.txt games/p5r/game.cpp runtime/src/hle_movie.cpp runtime/src/nvn/nvn_pipeline.cpp runtime/src/nvn/nvn_present.cpp runtime/src/nvn/nvn_sampler.cpp runtime/src/nvn/nvn_vk.h runtime/src/platform_linux.cpp"
git diff --name-only HEAD...upstream/main -- $OUR_FILES || true

if [ "${1:-}" = "--merge" ]; then
    echo ""
    echo "Merging upstream/main..."
    git merge --no-ff upstream/main -m "Merge upstream/main into p5r-linux"
    echo "Merge completed. Rebuild with: ninja -C private/p5r/build -j8 p5r"
else
    echo ""
    echo "Run '$0 --merge' to merge these commits into main."
fi
