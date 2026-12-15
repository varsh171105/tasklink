#!/usr/bin/env bash
# Save your ngrok access key (authtoken) for scripts/share.sh. The key is read from a hidden prompt, so it
# never shows on screen; ngrok stores it in its own settings file on this Mac.
set -uo pipefail
cd "$(dirname "$0")/.."
NGROK="${NGROK:-data/tools/ngrok-v3/ngrok}"

echo "Copy your authtoken from https://dashboard.ngrok.com/get-started/your-authtoken"
echo "then paste it here and press Enter. Nothing shows while you paste; that's normal."
read -rs TOKEN
echo
TOKEN="$(printf '%s' "$TOKEN" | tr -d '[:space:]')"
n=${#TOKEN}
if (( n > 0 && n % 2 == 0 )) && [[ "${TOKEN:0:n/2}" == "${TOKEN:n/2}" ]]; then
  TOKEN="${TOKEN:0:n/2}"  # pasted twice
fi
if [[ -z "$TOKEN" ]]; then
  echo "Nothing was pasted. Run this again."
  exit 1
fi
if "$NGROK" config add-authtoken "$TOKEN" >/dev/null 2>&1; then
  echo "Saved (${#TOKEN} characters). Go back to Claude and say: Saved"
else
  echo "ngrok didn't accept that. Copy the token again and re-run this."
  exit 1
fi
