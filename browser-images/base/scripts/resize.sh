#!/usr/bin/env bash
set -euo pipefail

WIDTH="${1:?Width required}"
HEIGHT="${2:?Height required}"

export DISPLAY=:99

# Ensure mode exists in Xvnc RandR and switch to it
MODE_NAME="${WIDTH}x${HEIGHT}"
if ! xrandr | grep -q " ${MODE_NAME} "; then
  MODELINE=$(cvt "$WIDTH" "$HEIGHT" 60 | grep Modeline | sed 's/Modeline //')
  MODE_LABEL=$(echo "$MODELINE" | awk '{print $1}' | tr -d '"')
  MODE_ARGS=$(echo "$MODELINE" | cut -d' ' -f2-)
  xrandr --newmode "$MODE_NAME" $MODE_ARGS 2>/dev/null || true
  OUTPUT=$(xrandr | awk '/ connected/{print $1; exit}')
  xrandr --addmode "$OUTPUT" "$MODE_NAME" 2>/dev/null || true
  xrandr --output "$OUTPUT" --mode "$MODE_NAME"
else
  xrandr -s "$MODE_NAME"
fi
