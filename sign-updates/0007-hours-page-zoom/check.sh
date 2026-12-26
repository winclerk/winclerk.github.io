#!/bin/bash
# After the update: the 1.19 files are in place, and the new status code writes a good hours week.
set -uo pipefail
: "${SIGN_DIR:?SIGN_DIR not set}"
grep -q "fitHours" "$SIGN_DIR/www/status.js" || { echo "status.js isn't the 1.19 one"; exit 1; }
grep -q "hp-pulse" "$SIGN_DIR/www/status.css" || { echo "status.css isn't the 1.19 one"; exit 1; }
grep -q "zoomToPrint" "$SIGN_DIR/www/sign.js" || { echo "sign.js isn't the 1.19 one"; exit 1; }
grep -q "1.19: which part of a changed day" "$SIGN_DIR/sign_status.py" || { echo "sign_status.py isn't the 1.19 one"; exit 1; }
out="$(${AS_USER:-} timeout 120 python3 "$SIGN_DIR/sign_status.py" --print 2>/dev/null)" || { echo "sign_status.py didn't run"; exit 1; }
printf '%s' "$out" | sed -n '/^{/,$p' | python3 -c '
import json, sys
j = json.loads(sys.stdin.read())
assert isinstance(j.get("days"), dict), "no days"
w = j.get("hours_week")
if w is not None:
    assert len(w["days"]) == 7, "hours week without 7 days"
    assert all("office_changed" in d and "phone_changed" in d for d in w["days"]), "no changed parts"
    assert w["title"] in ("This Week\x27s Hours", "Next Week\x27s Hours"), "old title"
print("status.json OK, hours page", "on" if w else "off", "every", j.get("hours_page_seconds"), "seconds")
' || { echo "sign_status.py --print didn't give a good status"; exit 1; }
exit 0
