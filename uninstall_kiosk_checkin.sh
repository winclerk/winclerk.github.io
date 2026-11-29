#!/bin/bash
# Winchester records kiosk: remove the status check-in. Run from your ADMIN account in Terminal:
#   type  bash  and a space, drag this file into the Terminal window, press Return.
# The kiosk itself keeps working. Pause or delete the check on healthchecks.io afterwards so it doesn't email.
set -u
DEST="${WK_DEST:-/Library/Application Support/Winchester Kiosk}"
AGENT="${WK_AGENT:-/Library/LaunchAgents/gov.winchester.kiosk-checkin.plist}"
SUDO="${WK_SUDO-sudo}"
echo "Removing the kiosk check-in. If asked for a password, type your admin password and press Return."
$SUDO rm -f "$AGENT" "$DEST/kiosk_checkin.py" "$DEST/checkin.json"
$SUDO rmdir "$DEST" 2>/dev/null
echo "Removed. Restart the iMac to stop it in the Kiosk account."
echo "Then pause or delete the kiosk's check on healthchecks.io so it doesn't send a 'down' email."
