#!/bin/bash
# Renders one of the theater's pre-rendered surroundings into the app's assets.
#   ./render.sh starry             final quality (takes a while)
#   ./render.sh starry --preview   quick, smaller, written to build/ instead
set -euo pipefail
cd "$(dirname "$0")"
BLENDER="${BLENDER:-$HOME/Applications/Blender.app/Contents/MacOS/Blender}"
scene="$1"
shift
"$BLENDER" -b --factory-startup -P "$scene.py" -- "$@" 2>&1 | grep -v -E "^(Fra:|  Fra:)|Sample [0-9]+/" || true
