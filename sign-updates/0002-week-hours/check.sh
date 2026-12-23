#!/bin/bash
# After the update: the new status code runs and writes a status.json with the week's hours.
set -uo pipefail
: "${SIGN_DIR:?SIGN_DIR not set}"
grep -q "renderHours" "$SIGN_DIR/www/status.js" || { echo "status.js isn't the 1.15 one"; exit 1; }
out="$(${AS_USER:-} timeout 120 python3 "$SIGN_DIR/sign_status.py" --print 2>/dev/null)" || { echo "sign_status.py didn't run"; exit 1; }
printf '%s' "$out" | sed -n '/^{/,$p' | python3 -c '
import json, sys
j = json.loads(sys.stdin.read())
w = j.get("hours_week")
assert isinstance(j.get("days"), dict), "no days"
assert w is None or (isinstance(w, dict) and len(w.get("days", [])) == 7), "hours_week looks wrong"
print("status.json OK, week page:", "on" if w else "off")
' || { echo "sign_status.py --print didn't give a good status"; exit 1; }
exit 0
