#!/bin/bash
# Renders the Quest Display showcase film. See README.md.
#   ./render.sh all                       everything, in order (resumes: frames already rendered are kept)
#   ./render.sh shot <name> [options]     one shot: opening cinema library great_hall breakdown atlas end
#   ./render.sh test <name> 1,96,192      test stills of a shot into build/tests/ (prints each one's time)
#   ./render.sh desktop | cards | edit    the screens' pictures, the words, the cut
#   ./render.sh audio                     the voice, music, effects and mix (build/audio/mix.wav)
#   ./render.sh cards --name "Your Name" [--clip]   then   ./render.sh edit --clip headset.mp4
set -euo pipefail
cd "$(dirname "$0")"
BLENDER="${BLENDER:-$HOME/Applications/Blender.app/Contents/MacOS/Blender}"
PY=build/audio-env/bin/python
mkdir -p build/logs

blender() {   # script, log name, args...
    local script="$1" log="build/logs/$2.log"
    shift 2
    echo "▸ $script $*"
    "$BLENDER" -b --factory-startup --python-exit-code 1 -P "$script" -- "$@" > "$log" 2>&1 \
        || { tail -30 "$log"; exit 1; }
    grep -E "^(Wrote|STILL|TIMES|flicker|breakdown|opening|cinema|library|great_hall|atlas|end|card)" "$log" || true
}

python() {    # script, log name, args...
    local script="$1" log="build/logs/$2.log"
    shift 2
    echo "▸ $script $*"
    "$PY" "$script" "$@" > "$log" 2>&1 || { tail -30 "$log"; exit 1; }
    grep -E "^(Wrote|voice|line)" "$log" || true
}

audio() {
    if [ ! -x "$PY" ]; then
        command -v uv > /dev/null || { echo "audio needs uv (https://docs.astral.sh/uv/)"; exit 1; }
        uv venv --python 3.12 build/audio-env -q
        VIRTUAL_ENV=build/audio-env uv pip install -q -r audio/requirements.txt
    fi
    [ -f build/audio/design/text.txt ] || python audio/voice.py voice_design design
    [ -f build/audio/lines/report.json ] || python audio/voice.py voice_lines lines
    python audio/voice.py voice_place place
    python audio/score.py score
    python audio/sfx.py sfx
    python audio/mix.py mix "$@"
}

shot() {
    local name="$1"
    shift
    case "$name" in
        atlas) blender atlas.py atlas "$@" ;;
        breakdown)
            for pass in wire clay lit; do blender room.py "breakdown_$pass" breakdown --pass "$pass" "$@"; done ;;
        *) blender room.py "$name" "$name" "$@" ;;
    esac
}

command="${1:-all}"
shift || true
case "$command" in
    desktop) blender desktop.py desktop ;;
    cards) blender cards.py cards "$@" ;;
    edit) blender edit.py edit "$@" ;;
    audio) audio "$@" ;;
    shot) shot "$@" ;;
    test)
        name="$1"; frames="${2:-1}"; shift 2 || shift 1
        case "$name" in
            atlas) blender atlas.py test_atlas --test "$frames" "$@" ;;
            *) blender room.py "test_$name" "$name" --test "$frames" "$@" ;;
        esac ;;
    all)
        [ -f build/desktop/main.png ] || blender desktop.py desktop
        blender cards.py cards
        for name in opening cinema library great_hall breakdown atlas end; do shot "$name"; done
        [ -f build/audio/mix.wav ] || audio
        blender edit.py edit ;;
    *) echo "unknown command: $command"; exit 1 ;;
esac
