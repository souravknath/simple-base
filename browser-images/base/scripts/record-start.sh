#!/usr/bin/env bash
set -euo pipefail

export DISPLAY=:99
PID_FILE="/tmp/ffmpeg_record.pid"
OUT_FILE="/tmp/recording.mp4"

if [ -f "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
  echo "Recording already active"
  exit 0
fi

rm -f "$OUT_FILE"

SIZE=$(xrandr 2>/dev/null | awk '/\*/ {print $1; exit}' || true)
SIZE="${SIZE:-${SCREEN_WIDTH:-1280}x${SCREEN_HEIGHT:-800}}"

nohup ffmpeg -y \
  -f x11grab -framerate 15 -video_size "$SIZE" -i :99.0 \
  -c:v libx264 -preset ultrafast -pix_fmt yuv420p -movflags +faststart \
  "$OUT_FILE" >/tmp/ffmpeg_record.log 2>&1 &

echo $! > "$PID_FILE"
echo "Recording started (pid=$!, size=$SIZE)"
