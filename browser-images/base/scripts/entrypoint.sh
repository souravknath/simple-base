#!/usr/bin/env bash
set -euo pipefail

export DISPLAY=:99
export SCREEN_WIDTH="${SCREEN_WIDTH:-1280}"
export SCREEN_HEIGHT="${SCREEN_HEIGHT:-800}"
export START_URL="${START_URL:-https://example.com}"

exec /usr/bin/supervisord -c /etc/supervisor/conf.d/browserstack.conf
