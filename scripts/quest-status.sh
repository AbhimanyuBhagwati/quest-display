#!/usr/bin/env bash
# How the Quest is connected, and how charged and warm it is.
#   scripts/quest-status.sh          one reading
#   scripts/quest-status.sh --watch  a reading every 10 s — handy for comparing heat between setups
set -uo pipefail

ADB="$(command -v adb || echo "$HOME/Library/Android/sdk/platform-tools/adb")"
# adb 34.x crashes with macOS libusb ("Check failed: terminated_"), which drops the authorization prompt.
export ADB_LIBUSB=0

reading() {
  if [[ "$("$ADB" get-state 2>/dev/null)" != "device" ]]; then
    echo "$(date +%H:%M:%S)  Quest not connected or USB debugging not allowed yet"
    return
  fi

  local model speed link battery level temp charge thermal
  model="$("$ADB" shell getprop ro.product.model | tr -d '\r')"

  speed="$("$ADB" shell 'cat /sys/class/udc/*/current_speed 2>/dev/null' | tr -d '\r' | head -1)"
  case "$speed" in
    super-speed-plus) link="USB 3 (10 Gb/s)" ;;
    super-speed)      link="USB 3 (5 Gb/s)" ;;
    high-speed)       link="USB 2 (480 Mb/s) — cable or port is limiting" ;;
    "")               link="USB (speed unknown)" ;;
    *)                link="USB $speed" ;;
  esac

  battery="$("$ADB" shell dumpsys battery | tr -d '\r')"
  level="$(awk -F': ' '/^  level:/ {print $2}' <<<"$battery")"
  temp="$(awk -F': ' '/^  temperature:/ {printf "%.1f", $2 / 10}' <<<"$battery")"
  case "$(awk -F': ' '/^  status:/ {print $2}' <<<"$battery")" in
    2) charge="charging" ;;
    5) charge="full" ;;
    *) charge="not charging" ;;
  esac

  case "$("$ADB" shell dumpsys thermalservice 2>/dev/null | tr -d '\r' | awk -F': ' '/^Thermal Status:/ {print $2; exit}')" in
    0) thermal="no throttling" ;;
    1) thermal="light throttling" ;;
    2) thermal="moderate throttling" ;;
    3) thermal="severe throttling" ;;
    4|5|6) thermal="critical — overheating" ;;
    *) thermal="thermal status unknown" ;;
  esac

  echo "$(date +%H:%M:%S)  $model · $link · battery $level% ($charge) · battery ${temp} °C · $thermal"
}

if [[ "${1:-}" == "--watch" ]]; then
  while true; do reading; sleep 10; done
else
  reading
fi
