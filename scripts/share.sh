#!/usr/bin/env bash
# Share TaskLink links with people on other networks, through ngrok.
#
# The tunnel forwards ONLY to TaskLink's public port (TASKLINK_PUBLIC_PORT, 8001), where every visitor is
# treated as someone with a link: they can open and run the task their link is for, and nothing else.
# While it runs, links copied on TaskLink's home page use the tunnel's address.
#
# First time only: create a free account at https://ngrok.com, then run scripts/ngrok-login.sh.
#
#   scripts/share.sh            (stop with Ctrl+C)
set -euo pipefail
cd "$(dirname "$0")/.."

PORT="${TASKLINK_PUBLIC_PORT:-8001}"
NGROK="${NGROK:-data/tools/ngrok-v3/ngrok}"
exec "$NGROK" http "127.0.0.1:${PORT}" --log stdout --log-format logfmt
