#!/bin/bash
# After the update: the hook is in, sign_checkin.py still runs, and its report says 1.23
# (and carries the week's hours whenever status.json has them).
set -uo pipefail
export SIGN_DIR
: "${SIGN_DIR:?SIGN_DIR not set}"
grep -q "import sign_week" "$SIGN_DIR/sign_checkin.py" || { echo "sign_checkin.py has no week hook"; exit 1; }
grep -qF 'window.SIGN_VERSION = "1.23 ' "$SIGN_DIR/www/sign.js" || { echo "sign.js isn't 1.23"; exit 1; }
python3 -c "import ast,sys; ast.parse(open(sys.argv[1]).read())" "$SIGN_DIR/sign_checkin.py" || { echo "sign_checkin.py is damaged"; exit 1; }
out="$(${AS_USER:-} timeout 120 python3 "$SIGN_DIR/sign_checkin.py" --print 2>/dev/null)" || { echo "sign_checkin.py --print didn't run"; exit 1; }
printf '%s' "$out" | sed -n '/^{/,$p' | python3 -c '
import json, os, sys
j = json.loads(sys.stdin.read())
v = (j.get("software") or {}).get("version")
assert v == "1.23", "check-in says version %r" % v
assert j.get("checked"), "check-in has no time"
w = j.get("hours_week")
try:
    st = json.load(open(os.path.join(os.environ["SIGN_DIR"], "www", "status.json"), encoding="utf-8"))
    has_week = len((st.get("hours_week") or {}).get("days") or []) == 7
except Exception:
    has_week = False
if has_week:
    assert w and len(w.get("days") or []) == 7, "check-in has no week of hours"
print("Check-in OK, sign software", v, "- week of hours:", (w or {}).get("range") or "none yet")
' || { echo "the check-in isn't right"; exit 1; }
exit 0
