#!/bin/bash
# Sign 1.18: on a change of hours, the phone number comes right under the hours line and the Clerk's
# note (such as "Merry Christmas Eve!") is the last line (Luke, Dec 24 2026). Only sign_status.py
# changes; the banner, its icon, the turns and the line limits are as in 1.17.
# Needs sign 1.17. Changes nothing if the files aren't the 1.17 ones. Backups: *.before-118.
# Undo (as admin):
#   cd ~/winchester-sign && for f in sign_status.py www/status.js www/status.css www/sign.js; do [ -f "$f.before-118" ] && cp "$f.before-118" "$f"; done && sudo reboot
set -euo pipefail
cd "$(dirname "$0")"
: "${SIGN_DIR:?SIGN_DIR not set}"
OLD_PY=afe4b82ec094cf2a28224e258804d4c84f03db90a7b0d284da7dcdbe935aa991
OLD_JS=1ba2efa40f854b2dce6b56527427396c137d22021cd1c7d62f46823da7d24171
OLD_CSS=6d9641e6e3538a0fba464bbb714c42965bef5666e135900107a2f0d83594bff7
OLD_VER='window.SIGN_VERSION = "1.17 notices take turns, after 1.16 holiday icons and line limits, after 1.15 week'"'"'s hours from the Clerk Hub'
NEW_VER='window.SIGN_VERSION = "1.18 phone under the hours, note last, after 1.17 notices take turns, after 1.16 holiday icons and line limits, after 1.15 week'"'"'s hours from the Clerk Hub'

sum() { sha256sum "$1" 2>/dev/null | cut -d' ' -f1; }
for f in sign_status.py www/status.js www/status.css www/sign.js; do
  [ -f "$SIGN_DIR/$f" ] || { echo "Can't find $SIGN_DIR/$f - changed nothing."; exit 1; }
done

# already in place?
if [ "$(sum "$SIGN_DIR/sign_status.py")" = "$(sum files/sign_status.py)" ] &&
   [ "$(sum "$SIGN_DIR/www/status.js")" = "$(sum files/www/status.js)" ] &&
   [ "$(sum "$SIGN_DIR/www/status.css")" = "$(sum files/www/status.css)" ] &&
   grep -qF "$NEW_VER" "$SIGN_DIR/www/sign.js"; then
  echo "Sign 1.18 is already in place."
  exit 10
fi

# must be exactly 1.17
bad=""
[ "$(sum "$SIGN_DIR/sign_status.py")" = "$OLD_PY" ] || bad="$bad sign_status.py"
[ "$(sum "$SIGN_DIR/www/status.js")" = "$OLD_JS" ] || bad="$bad www/status.js"
[ "$(sum "$SIGN_DIR/www/status.css")" = "$OLD_CSS" ] || bad="$bad www/status.css"
[ "$(grep -cF "$OLD_VER" "$SIGN_DIR/www/sign.js")" = "1" ] || bad="$bad www/sign.js"
if [ -n "$bad" ]; then
  echo "These aren't the sign 1.17 files this update expects:$bad"
  echo "Changed nothing."
  exit 1
fi

# check the new code before anything changes
python3 -m py_compile files/sign_status.py
rm -rf files/__pycache__

for f in sign_status.py www/status.js www/status.css www/sign.js; do
  [ -f "$SIGN_DIR/$f.before-118" ] || cp -p "$SIGN_DIR/$f" "$SIGN_DIR/$f.before-118"
done
install_over() {   # keep the file's owner and mode, replace its content in one step
  local src="$1" dst="$2" tmp
  tmp="$(mktemp "$dst.new.XXXXXX")"
  cat "$src" > "$tmp"
  chmod --reference="$dst" "$tmp"; chown --reference="$dst" "$tmp"
  mv -f "$tmp" "$dst"
}
install_over files/sign_status.py "$SIGN_DIR/sign_status.py"
install_over files/www/status.js "$SIGN_DIR/www/status.js"
install_over files/www/status.css "$SIGN_DIR/www/status.css"
tmp="$(mktemp)"
python3 - "$SIGN_DIR/www/sign.js" "$tmp" "$OLD_VER" "$NEW_VER" <<'PY'
import sys
src, out, old, new = sys.argv[1:5]
s = open(src, encoding="utf-8").read()
assert s.count(old) == 1
open(out, "w", encoding="utf-8").write(s.replace(old, new))
PY
install_over "$tmp" "$SIGN_DIR/www/sign.js"; rm -f "$tmp"

# write status.json once now with the new code, as the sign's user
${AS_USER:-} python3 "$SIGN_DIR/sign_status.py" >/dev/null 2>&1 || true
echo "Sign 1.18 installed: phone number under the hours, note last."
exit 0
