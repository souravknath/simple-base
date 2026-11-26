#!/usr/bin/env bash
set -euo pipefail

exec /usr/bin/firefox \
  --no-remote \
  --width "${SCREEN_WIDTH:-1280}" \
  --height "${SCREEN_HEIGHT:-800}" \
  "${START_URL:-https://example.com}"
