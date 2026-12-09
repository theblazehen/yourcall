#!/usr/bin/env bash
# Renders the README screenshots from the invented questions in this folder.
# Needs yourcall on PATH (or run as `uv run docs/demo/screenshots.sh`) and Chromium.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
out=$here/..
port=${PORT:-18799}
work=$(mktemp -d)
trap 'kill $(jobs -p) 2>/dev/null || true; rm -rf "$work"' EXIT

export XDG_CONFIG_HOME=$work/config XDG_DATA_HOME=$work/data XDG_STATE_HOME=$work/state
unset YOURCALL_PROJECT
mkdir -p "$work/homelab" "$work/blog"
(cd "$work/homelab" && yourcall init >/dev/null)
(cd "$work/blog" && yourcall init >/dev/null)
yourcall ask --project homelab "$here/backup.md" --diagram "$here/backup.svg" >/dev/null
yourcall ask --project blog "$here/publish.md" >/dev/null
yourcall ask --project homelab "$here/renew.md" >/dev/null

yourcall serve --port "$port" >/dev/null &
for _ in $(seq 50); do curl -sf "http://127.0.0.1:$port/api/state" >/dev/null && break; sleep 0.1; done

shot() { # file, extra chromium flags...
  local file=$1; shift
  chromium --headless=new --disable-gpu --no-sandbox --hide-scrollbars \
    --user-data-dir="$work/chrome" --window-size=1280,860 --force-device-scale-factor=2 \
    --virtual-time-budget=3000 --screenshot="$out/$file" "$@" "http://127.0.0.1:$port/" 2>/dev/null
}
shot screenshot-light.png --blink-settings=preferredColorScheme=1
shot screenshot-dark.png --blink-settings=preferredColorScheme=0

