#!/bin/bash
# Sign 1.25 (Luke, Dec 31 2026): notices leave the window 30 days after they were posted. They stay
# on the records portal and the website news post. Agendas don't change: they stay up until the
# meeting, as before.
#   - sign_update.py: a notice's last day on the window is its own date or the 30th day counting
#     the day it was posted (the "Posted" date the sign shows), whichever comes first. It comes
#     down at 12:01 AM the next day, like every posting. config.json may set "notice_max_days"
#     (0 = no limit); without it, 30.
#   - www/sign.js: only the version note -> 1.25 (sign_js_edits.json)
# Nothing on the screen looks different. No restart: sign_update.py runs fresh every few minutes.
# Needs sign 1.24. Changes nothing if the files aren't the ones it expects. Backups: *.before-125.
# Undo (as admin):
#   cd ~/winchester-sign && for f in sign_update.py www/sign.js; do [ -f "$f.before-125" ] && cp "$f.before-125" "$f"; done && python3 sign_update.py
set -euo pipefail
cd "$(dirname "$0")"
: "${SIGN_DIR:?SIGN_DIR not set}"
OLD_VER='window.SIGN_VERSION = "1.24 meetings coming up page, after 1.23'
NEW_VER='window.SIGN_VERSION = "1.25 notices leave after 30 days, after 1.24'

for f in sign_update.py www/sign.js; do
  [ -f "$SIGN_DIR/$f" ] || { echo "Can't find $SIGN_DIR/$f - changed nothing."; exit 1; }
done

# already in place?
if grep -q "def notice_last_day" "$SIGN_DIR/sign_update.py" && grep -qF "$NEW_VER" "$SIGN_DIR/www/sign.js"; then
  echo "Sign 1.25 is already in place."
  exit 10
fi

# must be exactly 1.24
if [ "$(grep -cF "$OLD_VER" "$SIGN_DIR/www/sign.js")" != "1" ]; then
  echo "www/sign.js isn't the sign 1.24 one this update expects. Changed nothing."
  exit 1
fi
if grep -q "def notice_last_day" "$SIGN_DIR/sign_update.py"; then
  echo "sign_update.py already has a notice time limit, but sign.js isn't 1.25. Changed nothing."
  exit 1
fi

# make the new files aside and check them before anything changes
tmp_py="$(mktemp --suffix=.py)"; tmp_js="$(mktemp)"
trap 'rm -f "$tmp_py" "$tmp_js"' EXIT
python3 - "$SIGN_DIR/sign_update.py" "$tmp_py" files/sign_update_edits.json "$SIGN_DIR/www/sign.js" "$tmp_js" files/sign_js_edits.json <<'PY'
import json, sys
def apply(src, out, edits, what):
    s = open(src, encoding="utf-8").read()
    for old, new in json.load(open(edits, encoding="utf-8"))["edits"]:
        if s.count(old) != 1:
            sys.exit(what + " isn't the one this update expects - changed nothing.")
        s = s.replace(old, new)
    open(out, "w", encoding="utf-8").write(s)
apply(sys.argv[1], sys.argv[2], sys.argv[3], "sign_update.py")
apply(sys.argv[4], sys.argv[5], sys.argv[6], "www/sign.js")
PY
python3 -c "import ast,sys; ast.parse(open(sys.argv[1], encoding='utf-8').read())" "$tmp_py" ||
  { echo "The new sign_update.py didn't pass its check. Changed nothing."; exit 1; }
# the 30-day rule itself, on the new file, before it goes in
python3 - "$tmp_py" <<'PY' || { echo "The new 30-day rule didn't pass its test. Changed nothing."; exit 1; }
import datetime as dt, importlib.util, sys
spec = importlib.util.spec_from_file_location("su_new", sys.argv[1])
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
d = dt.date.fromisoformat
f = m.notice_last_day
assert f(d("2027-04-06"), "2026-12-04", {}) == d("2027-01-02")
assert f(d("2027-01-05"), "2026-12-03", {}) == d("2027-01-01")
assert f(d("2027-01-01"), "2026-12-08", {}) == d("2027-01-01")
assert f(d("2027-04-06"), "", {}) == d("2027-04-06")
assert f(d("2027-04-06"), "2026-12-04", {"notice_max_days": 0}) == d("2027-04-06")
assert f(None, "2026-12-04", {}) is None
PY

for f in sign_update.py www/sign.js; do
  [ -f "$SIGN_DIR/$f.before-125" ] || cp -p "$SIGN_DIR/$f" "$SIGN_DIR/$f.before-125"
done
install_over() {   # keep the file's owner and mode, replace its content in one step
  local src="$1" dst="$2" t
  t="$(mktemp "$dst.new.XXXXXX")"
  cat "$src" > "$t"
  chmod --reference="$dst" "$t"; chown --reference="$dst" "$t"
  mv -f "$t" "$dst"
}
install_over "$tmp_py" "$SIGN_DIR/sign_update.py"
install_over "$tmp_js" "$SIGN_DIR/www/sign.js"
echo "Sign 1.25 installed: notices leave the window 30 days after they were posted."
exit 0
