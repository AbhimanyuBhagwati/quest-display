#!/usr/bin/env bash
# One command: build, install the Quest app, open the USB tunnel, start streaming.
#   scripts/run.sh             opens the picker in the headset
#   scripts/run.sh --theater   opens the dark theater instead
# Other options are passed to the Mac sender, e.g.  scripts/run.sh --test-pattern  or  --max-width 1920
set -euo pipefail

open=".PickerActivity"
args=()
for arg in "$@"; do
  if [[ "$arg" == "--theater" ]]; then open=".TheaterActivity"; else args+=("$arg"); fi
done

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PORT=28200
PACKAGE="dev.questdisplay.receiver"
ADB="$(command -v adb || echo "$HOME/Library/Android/sdk/platform-tools/adb")"
# adb 34.x crashes with macOS libusb ("Check failed: terminated_"), which drops the authorization prompt.
export ADB_LIBUSB=0
APK="$ROOT/quest/app/build/outputs/apk/debug/app-debug.apk"
# Gradle 8.11 runs on JDK 17–23.
export JAVA_HOME="${JAVA_HOME:-$(/usr/libexec/java_home -v 21 2>/dev/null || /usr/libexec/java_home -v 17)}"

adb_state() { "$ADB" devices | awk 'NR > 1 && NF >= 2 { print $2; exit }'; }
state="$(adb_state)"
if [[ "$state" == "unauthorized" ]]; then
  echo "Quest found over USB, but USB debugging isn't allowed yet."
  echo "  Put the headset on and accept \"Allow USB debugging\" — tick \"Always allow from this computer\","
  echo "  or it will ask again after every reconnect. No prompt? Replug the cable while wearing the headset."
  echo "Waiting…"
  until [[ "$(adb_state)" == "device" ]]; do sleep 1; done
  echo "Allowed."
  state=device
fi
case "$state" in
  device) ;;
  "")
    echo "No Quest found over USB."
    echo "  1. Plug it in with a data-capable USB-C cable"
    echo "  2. Turn on Developer Mode (Meta Horizon phone app → Devices → Headset settings)"
    exit 1 ;;
  *)
    echo "Quest found but not ready (adb state: $state). Try unplugging and replugging the cable."
    exit 1 ;;
esac

echo "Building…"
(cd "$ROOT/mac" && swift build -c release -q)
(cd "$ROOT/quest" && ./gradlew -q assembleDebug)

serial="$("$ADB" get-serialno)"
stamp="$ROOT/quest/app/build/.installed-$serial"
if [[ ! -f "$stamp" || "$APK" -nt "$stamp" ]]; then
  echo "Installing the Quest app…"
  "$ADB" install -r "$APK" >/dev/null
  touch "$stamp"
fi

# The USB tunnel: the Quest's localhost:$PORT now leads to this Mac's localhost:$PORT.
"$ADB" reverse "tcp:$PORT" "tcp:$PORT" >/dev/null
"$ADB" shell am start -n "$PACKAGE/$open" >/dev/null

exec "$ROOT/mac/.build/release/quest-display" --port "$PORT" ${args[@]+"${args[@]}"}
