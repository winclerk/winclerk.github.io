#!/bin/bash
# Sign 1.17: two or more notices take turns on the banner (Luke, Dec 23 2026).
#   - When a day has two or more notices (a closure coming up and a change of hours, say), the
#     banner shows each one for 10 seconds and rolls up to the next (Luke's pick C): the words and
#     icon rise out of view, the colour blends, and the next notice rises in from below. The dot, the
#     gold edge and the light sweep are unchanged. With one notice nothing changes.
#   - The sign and the web view take turns together (from the shared clock).
#   - Today's row on the "This week's hours" page is outlined all the way round instead of a
#     one-sided edge (Luke, Dec 23: no single left borders).
# Needs sign 1.16. Changes nothing if the files aren't the 1.16 ones. Backups: *.before-117.
# Undo (as admin):
#   cd ~/winchester-sign && for f in sign_status.py www/status.js www/status.css www/sign.js; do [ -f "$f.before-117" ] && cp "$f.before-117" "$f"; done && sudo reboot
set -euo pipefail
cd "$(dirname "$0")"
: "${SIGN_DIR:?SIGN_DIR not set}"
OLD_PY=a7019a916b83f15b0e22bac511e30a5d7cdfdd018c097e9aab7ea1124622a579
OLD_JS=a3a1d77cce01d1098be8c9afedd77ef23864bb711bb0c7132981b6c50b91744b
OLD_CSS=947041604aed728eca57a960cded6e55467c0ebb8799421eea24aa8d5df39c6d
OLD_VER='window.SIGN_VERSION = "1.16 holiday icons and line limits, after 1.15 week'"'"'s hours from the Clerk Hub'
NEW_VER='window.SIGN_VERSION = "1.17 notices take turns, after 1.16 holiday icons and line limits, after 1.15 week'"'"'s hours from the Clerk Hub'

sum() { sha256sum "$1" 2>/dev/null | cut -d' ' -f1; }
for f in sign_status.py www/status.js www/status.css www/sign.js; do
  [ -f "$SIGN_DIR/$f" ] || { echo "Can't find $SIGN_DIR/$f - changed nothing."; exit 1; }
done

# already in place?
if [ "$(sum "$SIGN_DIR/sign_status.py")" = "$(sum files/sign_status.py)" ] &&
   [ "$(sum "$SIGN_DIR/www/status.js")" = "$(sum files/www/status.js)" ] &&
   [ "$(sum "$SIGN_DIR/www/status.css")" = "$(sum files/www/status.css)" ] &&
   grep -qF "$NEW_VER" "$SIGN_DIR/www/sign.js"; then
  echo "Sign 1.17 is already in place."
  exit 10
fi

# must be exactly 1.16
bad=""
[ "$(sum "$SIGN_DIR/sign_status.py")" = "$OLD_PY" ] || bad="$bad sign_status.py"
[ "$(sum "$SIGN_DIR/www/status.js")" = "$OLD_JS" ] || bad="$bad www/status.js"
[ "$(sum "$SIGN_DIR/www/status.css")" = "$OLD_CSS" ] || bad="$bad www/status.css"
[ "$(grep -cF "$OLD_VER" "$SIGN_DIR/www/sign.js")" = "1" ] || bad="$bad www/sign.js"
if [ -n "$bad" ]; then
  echo "These aren't the sign 1.16 files this update expects:$bad"
  echo "Changed nothing."
  exit 1
fi

# check the new code before anything changes
python3 -m py_compile files/sign_status.py
rm -rf files/__pycache__

for f in sign_status.py www/status.js www/status.css www/sign.js; do
  [ -f "$SIGN_DIR/$f.before-117" ] || cp -p "$SIGN_DIR/$f" "$SIGN_DIR/$f.before-117"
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
echo "Sign 1.17 installed: two or more notices take turns on the banner."
exit 0
