#!/usr/bin/env bash
# Starts a Quest Display release: installs or updates the Quest app, opens the USB tunnel, and runs the
# Mac side. Run it from the unzipped release folder:
#   ./start.sh             opens the picker in the headset
#   ./start.sh --theater   opens the dark theater instead
# Other options go to quest-display (see ./quest-display --help).
set -euo pipefail

cd "$(dirname "$0")"
PORT=28200
PACKAGE="dev.questdisplay.receiver"
# adb's libusb backend crashes on some macOS versions ("Check failed: terminated_"), which also cancels
# the "Allow USB debugging" prompt; the native macOS backend doesn't.
export ADB_LIBUSB=0

open=".PickerActivity"
args=()
for arg in "$@"; do
  if [[ "$arg" == "--theater" ]]; then open=".TheaterActivity"; else args+=("$arg"); fi
done

ADB="$(command -v adb || true)"
if [[ -z "$ADB" ]]; then
  echo "adb isn't installed. Install it with:  brew install --cask android-platform-tools"
  exit 1
fi

# Downloaded files are quarantined by macOS; clear that so the Mac program can run.
xattr -d com.apple.quarantine quest-display 2>/dev/null || true

adb_state() { "$ADB" devices | awk 'NR > 1 && NF >= 2 { print $2; exit }'; }
state="$(adb_state)"
if [[ "$state" == "unauthorized" ]]; then
  echo "Quest found over USB, but USB debugging isn't allowed yet."
  echo "  Put the headset on and accept \"Allow USB debugging\" — tick \"Always allow from this computer\"."
  echo "  No prompt? Replug the cable while wearing the headset."
  echo "Waiting…"
  until [[ "$(adb_state)" == "device" ]]; do sleep 1; done
  echo "Allowed."
  state=device
fi
case "$state" in
  device) ;;
  "")
    echo "No Quest found over USB."
    echo "  1. Plug it in with a USB-C cable that carries data"
    echo "  2. Turn on Developer Mode (Meta Horizon phone app → Devices → Headset settings)"
    exit 1 ;;
  *)
    echo "Quest found but not ready (adb state: $state). Try unplugging and replugging the cable."
    exit 1 ;;
esac

# Install the Quest app the first time, or when this release carries a different version.
installed="$("$ADB" shell dumpsys package "$PACKAGE" | awk -F= '/versionName=/ { print $2; exit }' | tr -d '\r')"
bundled="$(cat VERSION 2>/dev/null || true)"
if [[ "$installed" != "$bundled" ]]; then
  echo "Installing the Quest app ($bundled)…"
  if ! "$ADB" install -r QuestDisplay.apk >/dev/null; then
    echo "If that says the signatures don't match (a copy built elsewhere is installed), run"
    echo "  adb uninstall $PACKAGE"
    echo "and start again."
    exit 1
  fi
fi

# The USB tunnel: the Quest's localhost:$PORT now leads to this Mac's localhost:$PORT.
"$ADB" reverse "tcp:$PORT" "tcp:$PORT" >/dev/null
"$ADB" shell am start -n "$PACKAGE/$open" >/dev/null

exec ./quest-display --port "$PORT" ${args[@]+"${args[@]}"}
