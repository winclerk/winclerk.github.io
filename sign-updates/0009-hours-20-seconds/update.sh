#!/bin/bash
# Sign 1.21 (Luke, Dec 26 2026): the "This Week's Hours" page shows 20 seconds each round instead
# of 15 (1.19). Only the default time changes; the page itself is as in 1.19/1.20.
# Needs sign 1.20. Changes nothing if the files aren't the 1.20 ones. Backups: *.before-121.
# Undo (as admin):
#   cd ~/winchester-sign && for f in sign_status.py www/status.js www/sign.js; do [ -f "$f.before-121" ] && cp "$f.before-121" "$f"; done && sudo reboot
set -euo pipefail
cd "$(dirname "$0")"
: "${SIGN_DIR:?SIGN_DIR not set}"
OLD_PY=2317c884e847cf421326443a97b0da2dd4db63802ddc2366e06bed9bcfd91874
OLD_JS=970d5c20544b1d8d3ae1e6513d82cfa3ad27b58d2072d0acd6e2a4eab26016e0
OLD_VER='window.SIGN_VERSION = "1.20 zoomed documents centered, after 1.19'
NEW_VER='window.SIGN_VERSION = "1.21 hours page 20 seconds, after 1.20'

sum() { sha256sum "$1" 2>/dev/null | cut -d' ' -f1; }
for f in sign_status.py www/status.js www/sign.js; do
  [ -f "$SIGN_DIR/$f" ] || { echo "Can't find $SIGN_DIR/$f - changed nothing."; exit 1; }
done

# already in place?
if [ "$(sum "$SIGN_DIR/sign_status.py")" = "$(sum files/sign_status.py)" ] &&
   [ "$(sum "$SIGN_DIR/www/status.js")" = "$(sum files/www/status.js)" ] &&
   grep -qF "$NEW_VER" "$SIGN_DIR/www/sign.js"; then
  echo "Sign 1.21 is already in place."
  exit 10
fi

# must be exactly 1.20
bad=""
[ "$(sum "$SIGN_DIR/sign_status.py")" = "$OLD_PY" ] || bad="$bad sign_status.py"
[ "$(sum "$SIGN_DIR/www/status.js")" = "$OLD_JS" ] || bad="$bad www/status.js"
[ "$(grep -cF "$OLD_VER" "$SIGN_DIR/www/sign.js")" = "1" ] || bad="$bad www/sign.js"
if [ -n "$bad" ]; then
  echo "These aren't the sign 1.20 files this update expects:$bad"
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
        sys.exit("sign.js isn't the 1.20 one this update expects - changed nothing.")
    s = s.replace(old, new)
open(out, "w", encoding="utf-8").write(s)
PY

for f in sign_status.py www/status.js www/sign.js; do
  [ -f "$SIGN_DIR/$f.before-121" ] || cp -p "$SIGN_DIR/$f" "$SIGN_DIR/$f.before-121"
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
install_over "$tmp" "$SIGN_DIR/www/sign.js"; rm -f "$tmp"

# write status.json once now with the new code, as the sign's user
${AS_USER:-} python3 "$SIGN_DIR/sign_status.py" >/dev/null 2>&1 || true
echo "Sign 1.21 installed: hours page shows 20 seconds."
exit 0
