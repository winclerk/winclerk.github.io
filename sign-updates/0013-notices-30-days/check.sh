#!/bin/bash
# After the update: sign_update.py has the 30-day rule and still reads, and sign.js says 1.25.
set -uo pipefail
: "${SIGN_DIR:?SIGN_DIR not set}"
grep -q "def notice_last_day" "$SIGN_DIR/sign_update.py" || { echo "sign_update.py has no 30-day rule"; exit 1; }
grep -qF 'window.SIGN_VERSION = "1.25 ' "$SIGN_DIR/www/sign.js" || { echo "sign.js isn't 1.25"; exit 1; }
grep -q "zoomToPrint" "$SIGN_DIR/www/sign.js" || { echo "sign.js lost the 1.19 zoom"; exit 1; }
python3 -c "import ast,sys; ast.parse(open(sys.argv[1], encoding='utf-8').read())" "$SIGN_DIR/sign_update.py" || { echo "sign_update.py is damaged"; exit 1; }
${AS_USER:-} python3 - "$SIGN_DIR/sign_update.py" <<'PY' || { echo "the 30-day rule doesn't work on the sign"; exit 1; }
import datetime as dt, importlib.util, sys
spec = importlib.util.spec_from_file_location("su_check", sys.argv[1])
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
cfg = m.load_config()
last = m.notice_last_day(dt.date(2027, 4, 6), "2026-12-04", cfg)
print("30-day rule OK: notice_max_days =", cfg.get("notice_max_days"), "- a notice posted Dec 4 shows through", last.isoformat())
PY
exit 0
