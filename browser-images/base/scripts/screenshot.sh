#!/usr/bin/env bash
set -euo pipefail

export DISPLAY=:99
TMP_FILE="/tmp/screenshot_$$.png"
trap 'rm -f "$TMP_FILE"' EXIT

scrot -z -o "$TMP_FILE"
cat "$TMP_FILE"
