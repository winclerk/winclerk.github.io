#!/bin/bash
# Sign 1.19 (Luke, Dec 25-26 2026):
#  - the "This Week's Hours" page redrawn (design A): a compact table that grows to fill its space,
#    day name over the date, Saturday and Sunday in one row unless they differ, closed days dark red,
#    changed days teal with a gold "CHANGED THIS WEEK" chip under the part that changed, today with
#    a gold outline that pulses three times, "Normal hours" on two lines; shown 15 seconds (was 20);
#  - documents zoomed to their printed part (blank paper above and below trimmed to a 1/4-inch edge,
#    side borders kept; scanner specks ignored); with no banner a page looks as before;
#  - footer: "Town Hall Hours" while the hours page is up; "Scan with your phone" on a document.
# Needs sign 1.18. Changes nothing if the files aren't the 1.18 ones. Backups: *.before-119.
# Undo (as admin):
#   cd ~/winchester-sign && for f in sign_status.py www/status.js www/status.css www/sign.js; do [ -f "$f.before-119" ] && cp "$f.before-119" "$f"; done && sudo reboot
set -euo pipefail
cd "$(dirname "$0")"
: "${SIGN_DIR:?SIGN_DIR not set}"
OLD_PY=df1af07b099a1f411f0cc282197b788cd92fde7be0d3474aeb13935cc3e047f4
OLD_JS=1ba2efa40f854b2dce6b56527427396c137d22021cd1c7d62f46823da7d24171
OLD_CSS=6d9641e6e3538a0fba464bbb714c42965bef5666e135900107a2f0d83594bff7
OLD_VER='window.SIGN_VERSION = "1.18 phone under the hours, note last, after 1.17'
NEW_VER='window.SIGN_VERSION = "1.19 hours page redrawn, documents zoomed to the printed part, after 1.18 phone under the hours'

sum() { sha256sum "$1" 2>/dev/null | cut -d' ' -f1; }
for f in sign_status.py www/status.js www/status.css www/sign.js; do
  [ -f "$SIGN_DIR/$f" ] || { echo "Can't find $SIGN_DIR/$f - changed nothing."; exit 1; }
done

# already in place?
if [ "$(sum "$SIGN_DIR/sign_status.py")" = "$(sum files/sign_status.py)" ] &&
   [ "$(sum "$SIGN_DIR/www/status.js")" = "$(sum files/www/status.js)" ] &&
   [ "$(sum "$SIGN_DIR/www/status.css")" = "$(sum files/www/status.css)" ] &&
   grep -qF "$NEW_VER" "$SIGN_DIR/www/sign.js"; then
  echo "Sign 1.19 is already in place."
  exit 10
fi

# must be exactly 1.18
bad=""
[ "$(sum "$SIGN_DIR/sign_status.py")" = "$OLD_PY" ] || bad="$bad sign_status.py"
[ "$(sum "$SIGN_DIR/www/status.js")" = "$OLD_JS" ] || bad="$bad www/status.js"
[ "$(sum "$SIGN_DIR/www/status.css")" = "$OLD_CSS" ] || bad="$bad www/status.css"
[ "$(grep -cF "$OLD_VER" "$SIGN_DIR/www/sign.js")" = "1" ] || bad="$bad www/sign.js"
if [ -n "$bad" ]; then
  echo "These aren't the sign 1.18 files this update expects:$bad"
  echo "Changed nothing."
  exit 1
fi

# check the new code and make the new sign.js before anything changes
python3 -m py_compile files/sign_status.py
rm -rf files/__pycache__
tmp="$(mktemp)"
python3 - "$SIGN_DIR/www/sign.js" "$tmp" files/sign_js_edits.json <<'PY'
import json, sys
src, out, edits = sys.argv[1:4]
s = open(src, encoding="utf-8").read()
for old, new in json.load(open(edits, encoding="utf-8"))["edits"]:
    if s.count(old) != 1:
        sys.exit("sign.js isn't the 1.18 one this update expects - changed nothing.")
    s = s.replace(old, new)
open(out, "w", encoding="utf-8").write(s)
PY

for f in sign_status.py www/status.js www/status.css www/sign.js; do
  [ -f "$SIGN_DIR/$f.before-119" ] || cp -p "$SIGN_DIR/$f" "$SIGN_DIR/$f.before-119"
done
install_over() {   # keep the file's owner and mode, replace its content in one step
  local src="$1" dst="$2" t
  t="$(mktemp "$dst.new.XXXXXX")"
  cat "$src" > "$t"
  chmod --reference="$dst" "$t"; chown --reference="$dst" "$t"
  mv -f "$t" "$dst"
}
install_over files/sign_status.py "$SIGN_DIR/sign_status.py"
install_over files/www/status.js "$SIGN_DIR/www/status.js"
install_over files/www/status.css "$SIGN_DIR/www/status.css"
install_over "$tmp" "$SIGN_DIR/www/sign.js"; rm -f "$tmp"

# write status.json once now with the new code, as the sign's user
${AS_USER:-} python3 "$SIGN_DIR/sign_status.py" >/dev/null 2>&1 || true
echo "Sign 1.19 installed: hours page redrawn, documents zoomed to the printed part."
exit 0
