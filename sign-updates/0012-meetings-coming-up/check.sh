#!/bin/bash
# After the update: the 1.24 files are in place and status.json has the coming-up list (empty is fine).
set -uo pipefail
: "${SIGN_DIR:?SIGN_DIR not set}"
grep -q "1.24: a \"Meetings coming up\" page" "$SIGN_DIR/sign_status.py" || { echo "sign_status.py isn't the 1.24 one"; exit 1; }
grep -q "function renderComing" "$SIGN_DIR/www/status.js" || { echo "status.js isn't the 1.24 one"; exit 1; }
grep -q "\.cu-page" "$SIGN_DIR/www/status.css" || { echo "status.css isn't the 1.24 one"; exit 1; }
grep -qF 'window.SIGN_VERSION = "1.24 ' "$SIGN_DIR/www/sign.js" || { echo "sign.js isn't 1.24"; exit 1; }
grep -q "zoomToPrint" "$SIGN_DIR/www/sign.js" || { echo "sign.js lost the 1.19 zoom"; exit 1; }
out="$(${AS_USER:-} timeout 120 python3 "$SIGN_DIR/sign_status.py" --print 2>/dev/null)" || { echo "sign_status.py didn't run"; exit 1; }
printf '%s' "$out" | sed -n '/^{/,$p' | python3 -c '
import json, sys
j = json.loads(sys.stdin.read())
assert isinstance(j.get("days"), dict), "no days"
assert isinstance(j.get("coming_up"), list), "no coming_up list"
print("status.json OK,", len(j["coming_up"]), "meeting(s) coming up with no agenda yet")
' || { echo "sign_status.py --print didn't give a good status"; exit 1; }
exit 0
