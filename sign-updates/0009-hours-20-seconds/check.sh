#!/bin/bash
# After the update: the 1.21 files are in place and status.json asks for 20 seconds.
set -uo pipefail
: "${SIGN_DIR:?SIGN_DIR not set}"
grep -q "1.21: back to 20" "$SIGN_DIR/sign_status.py" || { echo "sign_status.py isn't the 1.21 one"; exit 1; }
grep -q "hours_page_seconds) || 20" "$SIGN_DIR/www/status.js" || { echo "status.js isn't the 1.21 one"; exit 1; }
grep -q "zoomToPrint" "$SIGN_DIR/www/sign.js" || { echo "sign.js lost the 1.19 zoom"; exit 1; }
out="$(${AS_USER:-} timeout 120 python3 "$SIGN_DIR/sign_status.py" --print 2>/dev/null)" || { echo "sign_status.py didn't run"; exit 1; }
printf '%s' "$out" | sed -n '/^{/,$p' | python3 -c '
import json, sys
j = json.loads(sys.stdin.read())
assert isinstance(j.get("days"), dict), "no days"
print("status.json OK, hours page every", j.get("hours_page_seconds"), "seconds")
' || { echo "sign_status.py --print didn't give a good status"; exit 1; }
exit 0
