#!/bin/bash
# Town of Winchester window sign - turn on automatic updates from GitHub (one time).
#
# What it does:
#   - Puts the updater (sign_autoupdate.py) in /usr/local/lib/winchester-sign-autoupdate/, owned by
#     the system so nothing running as the sign's user can change it.
#   - Adds winchester-sign-autoupdate.timer: every 30 minutes the Pi asks GitHub
#     (winclerk/winclerk.github.io, folder sign-updates/) whether there is a new update, and
#     right away when Sync sign is pressed in the Clerk Hub (the timer ticks every minute but
#     only asks GitHub on those two occasions).
#     Nothing on the Pi becomes reachable from outside, and no Claude or credits are used.
#   - Only updates whose every change came in through a pull request merged by winclerk run.
#   - Then looks once right away and installs the first update, a test that changes nothing.
#   - Does not restart the Pi or blank the window.
#
# Run as the normal user (not sudo):
#     bash install_autoupdate.sh
# Running it again is safe: it keeps the settings file and only refreshes the program.
#
# To switch automatic updates off for a while (paste, then the sign works exactly as before):
#     sudo systemctl disable --now winchester-sign-autoupdate.timer
# To turn them back on:
#     sudo systemctl enable --now winchester-sign-autoupdate.timer
# To remove it completely:
#     sudo systemctl disable --now winchester-sign-autoupdate.timer
#     sudo rm -f /etc/systemd/system/winchester-sign-autoupdate.service /etc/systemd/system/winchester-sign-autoupdate.timer
#     sudo rm -rf /usr/local/lib/winchester-sign-autoupdate /usr/local/bin/winchester-sign-autoupdate /etc/winchester-sign-autoupdate.json
#     sudo systemctl daemon-reload
# (The record of installed updates stays in /var/lib/winchester-sign-autoupdate.)
set -euo pipefail

RAW_BASE="${SIGN_AU_RAW_BASE:-https://raw.githubusercontent.com/winclerk/winclerk.github.io/main/sign-autoupdate}"
ME="$(id -un)"
HOME_DIR="$(getent passwd "$ME" | cut -d: -f6)"
DIR="${SIGN_DIR:-$HOME_DIR/winchester-sign}"
LIB=/usr/local/lib/winchester-sign-autoupdate
CONF=/etc/winchester-sign-autoupdate.json
UNITS=/etc/systemd/system

if [ "$(id -u)" -eq 0 ]; then echo "Please run this WITHOUT sudo:   bash install_autoupdate.sh"; exit 1; fi
for f in www/index.html config.json; do
  [ -f "$DIR/$f" ] || { echo "Can't find $f in $DIR - is the sign installed? Nothing was changed."; exit 1; }
done
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 7) else 1)' || {
  echo "This Pi's Python is too old for the updater. Nothing was changed. Send this screen to Claude."; exit 1; }
echo "== Turning on automatic sign updates for user '$ME' (sign folder $DIR)"
echo "   Enter the sign's password if asked (nothing shows while you type)."
sudo -v

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ -f "$HERE/sign_autoupdate.py" ]; then
  cp "$HERE/sign_autoupdate.py" "$WORK/sign_autoupdate.py"
else
  echo "== Downloading the updater from GitHub"
  curl -fsSL "$RAW_BASE/sign_autoupdate.py" -o "$WORK/sign_autoupdate.py" || {
    echo "!! Couldn't download the updater. Check the sign is online and try again. Nothing was changed."; exit 1; }
fi
python3 -c "import ast,sys; ast.parse(open(sys.argv[1]).read())" "$WORK/sign_autoupdate.py" 2>/dev/null || {
  echo "!! The downloaded updater is damaged. Try again in a few minutes. Nothing was changed."; exit 1; }
grep -q 'winchester-sign-autoupdate' "$WORK/sign_autoupdate.py" || {
  echo "!! That isn't the sign updater. Nothing was changed. Send this screen to Claude."; exit 1; }

echo "== Installing the updater"
sudo install -d -m 0755 -o root -g root "$LIB"
sudo install -m 0755 -o root -g root "$WORK/sign_autoupdate.py" "$LIB/sign_autoupdate.py"
sudo ln -sfn "$LIB/sign_autoupdate.py" /usr/local/bin/winchester-sign-autoupdate
sudo install -d -m 0755 -o root -g root /var/lib/winchester-sign-autoupdate
if sudo test -f "$CONF"; then
  echo "   Keeping the existing settings in $CONF"
else
  printf '{\n  "enabled": true,\n  "sign_user": "%s",\n  "sign_dir": "%s"\n}\n' "$ME" "$DIR" | sudo tee "$CONF" >/dev/null
  sudo chmod 0644 "$CONF"
  echo "   Settings saved in $CONF"
fi

echo "== Adding the 30-minute check (winchester-sign-autoupdate.timer)"
sudo tee "$UNITS/winchester-sign-autoupdate.service" >/dev/null <<EOF
[Unit]
Description=Winchester window sign - install approved updates from GitHub
Wants=network-online.target
After=network-online.target

[Service]
Type=oneshot
ExecStart=/usr/bin/python3 $LIB/sign_autoupdate.py
TimeoutStartSec=75min
Nice=10
EOF
sudo tee "$UNITS/winchester-sign-autoupdate.timer" >/dev/null <<EOF
[Unit]
Description=Winchester window sign - approved updates (GitHub every 30 minutes, or on Sync sign)

[Timer]
OnBootSec=5min
OnUnitActiveSec=1min
AccuracySec=10s

[Install]
WantedBy=timers.target
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now winchester-sign-autoupdate.timer >/dev/null 2>&1

echo "== Looking for updates now (the first one is a test that changes nothing)"
# (Switching the timer on can start a check right away; --wait lets that one finish first.)
sudo /usr/bin/python3 "$LIB/sign_autoupdate.py" --now --wait || true
echo
/usr/bin/python3 "$LIB/sign_autoupdate.py" --status || true
echo

PROBLEM=""
[ "$(systemctl is-active winchester-sign-autoupdate.timer)" = "active" ] || PROBLEM="the 30-minute check isn't switched on"
if [ -z "$PROBLEM" ]; then
  sudo python3 -c "import json,sys; s=json.load(open(sys.argv[1])); r=s['updates']['0001-test-automatic-updates']; sys.exit(0 if r.get('status')=='applied' else 1)" \
    /var/lib/winchester-sign-autoupdate/state.json 2>/dev/null \
    || PROBLEM="the test update didn't come through yet (see the lines above)"
fi
if [ -n "$PROBLEM" ]; then
  echo "!! Problem: $PROBLEM."
  echo "   The sign itself is unchanged and keeps working. Send this screen to Claude."
  exit 1
fi
echo "OK - automatic updates are on. The test update came through from GitHub."
echo "From now on, sign updates you merge on GitHub install by themselves (usually after 5 PM)."
echo "See what's installed any time:   winchester-sign-autoupdate --status"
exit 0
