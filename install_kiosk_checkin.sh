#!/bin/bash
# Winchester records kiosk: install the status check-in (Clerk Hub, winchesterwi.com/status,
# email alerts). Run it from your ADMIN account (not Kiosk) in Terminal:
#   type  bash  and a space, drag this file into the Terminal window, press Return.
# Safe to run again (for example to change the ping URL); it keeps the old URL if you just press Return.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
DEST="${WK_DEST:-/Library/Application Support/Winchester Kiosk}"
AGENT="${WK_AGENT:-/Library/LaunchAgents/gov.winchester.kiosk-checkin.plist}"
SUDO="${WK_SUDO-sudo}"
OWNER="${WK_OWNER:-root:wheel}"
PY="${WK_PYTHON:-/usr/bin/python}"

echo
echo "Winchester kiosk check-in installer"
echo "-----------------------------------"
for f in kiosk_checkin.py gov.winchester.kiosk-checkin.plist; do
  if [ ! -f "$HERE/$f" ]; then
    echo "Can't find $f next to this installer. Keep all the files from the zip in one folder."
    exit 1
  fi
done
if [ "$(id -un)" = "kiosk" ]; then
  echo "This is the Kiosk account. Log out, log into your admin account, and run it there."
  exit 1
fi
if [ -z "${WK_SKIP_USER_CHECK:-}" ] && ! id kiosk >/dev/null 2>&1; then
  echo "There's no account named 'kiosk' on this Mac. The kiosk setup guide (step 1.1) creates it."
  exit 1
fi

OLD=""
if [ -f "$DEST/checkin.json" ]; then
  OLD="$("$PY" -c 'import json,sys; print(json.load(open(sys.argv[1])).get("ping_url",""))' "$DEST/checkin.json" 2>/dev/null)"
fi
echo
echo "Paste the kiosk's Healthchecks.io ping URL (it starts with https://hc-ping.com/) and press Return."
if [ -n "$OLD" ]; then echo "Or just press Return to keep the current one: $OLD"; fi
read -r URL
URL="$(printf '%s' "$URL" | tr -d '[:space:]')"
if [ -z "$URL" ]; then URL="$OLD"; fi
if [[ ! "$URL" =~ ^https://hc-ping\.com/[A-Za-z0-9._/-]+$ ]]; then
  echo "That doesn't look like a Healthchecks.io ping URL. Copy it from the check's page on healthchecks.io and run this again."
  exit 1
fi

echo
echo "Installing. If asked for a password, type your admin password (nothing shows as you type) and press Return."
$SUDO mkdir -p "$DEST" || { echo "Couldn't create $DEST."; exit 1; }
$SUDO cp "$HERE/kiosk_checkin.py" "$DEST/kiosk_checkin.py" || exit 1
printf '{"ping_url": "%s"}\n' "$URL" | $SUDO tee "$DEST/checkin.json" >/dev/null || exit 1
$SUDO chown -R "$OWNER" "$DEST" && $SUDO chmod 755 "$DEST" && $SUDO chmod 644 "$DEST/kiosk_checkin.py" "$DEST/checkin.json" || exit 1
$SUDO cp "$HERE/gov.winchester.kiosk-checkin.plist" "$AGENT" || exit 1
$SUDO chown "$OWNER" "$AGENT" && $SUDO chmod 644 "$AGENT" || exit 1

echo
echo "Sending a test ping to Healthchecks.io..."
if WK_CONFIG="$DEST/checkin.json" "$PY" "$DEST/kiosk_checkin.py" --test; then
  echo
  echo "Done. Restart the iMac. Once the Kiosk account logs in, the kiosk checks in every minute."
  echo "On healthchecks.io the check should turn green within about 2 minutes of the restart."
else
  echo
  echo "Installed, but the test ping didn't get through. Check the ping URL and that the iMac is online, then run this again."
  exit 1
fi
