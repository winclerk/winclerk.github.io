#!/bin/bash
# After the update: the new status code runs, and every notice (second ones too) comes with its line sizes.
set -uo pipefail
: "${SIGN_DIR:?SIGN_DIR not set}"
grep -q "TURN_MS" "$SIGN_DIR/www/status.js" || { echo "status.js isn't the 1.17 one"; exit 1; }
grep -q "1.18: the number right under the hours" "$SIGN_DIR/sign_status.py" || { echo "sign_status.py isn't the 1.18 one"; exit 1; }
grep -q "sb-roll-out" "$SIGN_DIR/www/status.css" || { echo "status.css isn't the 1.17 one"; exit 1; }
out="$(${AS_USER:-} timeout 120 python3 "$SIGN_DIR/sign_status.py" --print 2>/dev/null)" || { echo "sign_status.py didn't run"; exit 1; }
printf '%s' "$out" | sed -n '/^{/,$p' | python3 -c '
import json, sys
j = json.loads(sys.stdin.read())
days = j.get("days")
assert isinstance(days, dict), "no days"
n = 0
for k, v in days.items():
    if v.get("lines"):
        assert isinstance(v.get("big"), int) and v["big"] >= 1, "no line sizes for " + k
        n += 1
    for m in v.get("more", []):
        assert m.get("lines") and isinstance(m.get("big"), int), "a second notice without lines on " + k
print("status.json OK,", n, "banner days with line sizes")
' || { echo "sign_status.py --print didn't give a good status"; exit 1; }
exit 0
