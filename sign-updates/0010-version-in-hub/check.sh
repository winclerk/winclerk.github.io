#!/bin/bash
# After the update: the hook is in, sign_checkin.py still runs, and its report says 1.22.
set -uo pipefail
: "${SIGN_DIR:?SIGN_DIR not set}"
grep -q "import sign_software" "$SIGN_DIR/sign_checkin.py" || { echo "sign_checkin.py has no software hook"; exit 1; }
grep -qF 'window.SIGN_VERSION = "1.22 ' "$SIGN_DIR/www/sign.js" || { echo "sign.js isn't 1.22"; exit 1; }
python3 -c "import ast,sys; ast.parse(open(sys.argv[1]).read())" "$SIGN_DIR/sign_checkin.py" || { echo "sign_checkin.py is damaged"; exit 1; }
out="$(${AS_USER:-} timeout 120 python3 "$SIGN_DIR/sign_checkin.py" --print 2>/dev/null)" || { echo "sign_checkin.py --print didn't run"; exit 1; }
printf '%s' "$out" | sed -n '/^{/,$p' | python3 -c '
import json, sys
j = json.loads(sys.stdin.read())
v = (j.get("software") or {}).get("version")
assert v == "1.22", "check-in says version %r" % v
assert j.get("checked"), "check-in has no time"
print("Check-in OK, sign software", v)
' || { echo "the check-in doesn't report version 1.22"; exit 1; }
exit 0
