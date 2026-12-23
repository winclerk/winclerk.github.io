#!/bin/bash
# Sync sign also checks for sign updates (updater 1.1). No restart; the window doesn't change.
#   - sign_refresh.py: when it sees a new Sync sign note from the Clerk Hub, it also touches
#     cache/autoupdate-request.
#   - The updater (1.1) runs every minute but only asks GitHub every 30 minutes, or right away
#     when that file changes. A Sync sign press installs approved updates at once, even in
#     office hours. Also: the one-time setup now waits for a check that's already running.
# Undo: the automatic rollback covers every file here. By hand: copy
#   ~/winchester-sign/sign_refresh.py.before-autoupdate-request back over sign_refresh.py.
set -euo pipefail
LIB="${SIGN_AU_LIB:-/usr/local/lib/winchester-sign-autoupdate}"
UNITS="${SIGN_SYSTEMD_DIR:-/etc/systemd/system}"
R="$SIGN_DIR/sign_refresh.py"
MARK="autoupdate-request"

[ -f "$R" ] || { echo "Can't find sign_refresh.py (the Sync sign helper) - changed nothing."; exit 1; }
[ -f "$LIB/sign_autoupdate.py" ] || { echo "The updater isn't where it should be ($LIB) - changed nothing."; exit 1; }
python3 -c "import ast,sys; ast.parse(open(sys.argv[1]).read())" files/sign_autoupdate.py
grep -q 'VERSION = "1.1"' files/sign_autoupdate.py

already=1

# 1. sign_refresh.py: touch the request file when a new Sync sign note arrives
if grep -q "$MARK" "$R"; then
  echo "sign_refresh.py: already tells the updater about Sync sign"
else
  already=0
  python3 - "$R" <<'PY'
import os, shutil, sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
anchor = '                    st["requested"] = note.get("requested")\n'
add = ('                    try:   # Sync sign also asks the sign updater to look now (autoupdate-request)\n'
       '                        with open(os.path.join(HERE, "cache", "autoupdate-request"), "w", encoding="utf-8") as f:\n'
       '                            f.write(str(note.get("requested") or ""))\n'
       '                    except OSError:\n'
       '                        pass\n')
if text.count(anchor) != 1:
    print("sign_refresh.py isn't the version this update expects - changed nothing.")
    sys.exit(3)
new = text.replace(anchor, anchor + add)
compile(new, path, "exec")
if not os.path.exists(path + ".before-autoupdate-request"):
    shutil.copy2(path, path + ".before-autoupdate-request")
tmp = path + ".tmp-au"
with open(tmp, "w", encoding="utf-8") as f:
    f.write(new)
shutil.copymode(path, tmp)
os.replace(tmp, path)
print("sign_refresh.py: now tells the updater when Sync sign is pressed")
PY
fi

# 2. the updater itself (1.1)
if cmp -s files/sign_autoupdate.py "$LIB/sign_autoupdate.py"; then
  echo "updater: already 1.1"
else
  already=0
  install -m 0755 files/sign_autoupdate.py "$LIB/sign_autoupdate.py.new"
  mv -f "$LIB/sign_autoupdate.py.new" "$LIB/sign_autoupdate.py"
  [ -n "${SIGN_FAKE_SYSTEM:-}" ] || chown root:root "$LIB/sign_autoupdate.py"
  echo "updater: now version 1.1"
fi

# 3. the timer ticks every minute (it only asks GitHub every 30 minutes or on Sync sign)
TIMER="[Unit]
Description=Winchester window sign - approved updates (GitHub every 30 minutes, or on Sync sign)

[Timer]
OnBootSec=5min
OnUnitActiveSec=1min
AccuracySec=10s

[Install]
WantedBy=timers.target
"
if [ -f "$UNITS/winchester-sign-autoupdate.timer" ] && [ "$(cat "$UNITS/winchester-sign-autoupdate.timer")" = "$(printf '%s' "$TIMER")" ]; then
  echo "timer: already every minute"
else
  already=0
  printf '%s' "$TIMER" > "$UNITS/winchester-sign-autoupdate.timer"
  if [ -z "${SIGN_FAKE_SYSTEM:-}" ]; then
    systemctl daemon-reload
    systemctl restart winchester-sign-autoupdate.timer
  fi
  echo "timer: now every minute"
fi

if [ "$already" -eq 1 ]; then exit 10; fi
echo "Done. Next time you press Sync sign, the sign also looks for approved updates within about 2 minutes."
exit 0
