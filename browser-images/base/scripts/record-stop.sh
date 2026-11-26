#!/usr/bin/env bash
set -euo pipefail

PID_FILE="/tmp/ffmpeg_record.pid"
OUT_FILE="/tmp/recording.mp4"

if [ -f "$PID_FILE" ]; then
  PID=$(cat "$PID_FILE")
  if kill -0 "$PID" 2>/dev/null; then
    kill -INT "$PID" 2>/dev/null || true
    for _ in $(seq 1 40); do
      if ! kill -0 "$PID" 2>/dev/null; then
        break
      fi
      sleep 0.25
    done
    kill -9 "$PID" 2>/dev/null || true
  fi
  rm -f "$PID_FILE"
fi

if [ ! -f "$OUT_FILE" ]; then
  echo "No recording file found" >&2
  exit 1
fi

cat "$OUT_FILE"
rm -f "$OUT_FILE"
