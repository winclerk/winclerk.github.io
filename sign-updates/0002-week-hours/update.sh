#!/bin/bash
# Sign 1.15: "This week's hours" from the Clerk Hub (Luke's pick, Dec 22 2026: weekly hours page).
#   - sign_status.py also reads sign-hours.json, which the Clerk Hub's "This week's hours" section
#     saves in the ClerkHubStatus folder (next to sign-closure.json, same login, same schedule).
#     The hub's usual hours replace the office_days / office_hours / phone_days / phone_hours
#     settings in config.json while that note is there.
#   - A day closed there shows like a Clerk Hub closure (dark red banner, 2 days ahead and on the
#     day). A day with different hours gets a teal "Town Hall hours change" banner. A holiday
#     marked open in the hub no longer shows as closed.
#   - status.js adds one "This week's hours" page to each round (Monday to Sunday; next week's
#     on Saturday and Sunday), shown the same way as the weather page. With no note from the hub
#     it shows the usual hours from config.json and the holidays.
#   - Without sign-hours.json the banners are exactly what 1.14 shows.
# Needs sign 1.14. Changes nothing if the files aren't the 1.14 ones. Backups: *.before-115.
# Undo (as admin):
#   cd ~/winchester-sign && for f in sign_status.py www/status.js www/status.css www/sign.js; do [ -f "$f.before-115" ] && cp "$f.before-115" "$f"; done && sudo reboot
set -euo pipefail
cd "$(dirname "$0")"
: "${SIGN_DIR:?SIGN_DIR not set}"
OLD_PY=5bef4958c3e3e35a6f92aabb826c1600f4f67c9d7409ef07b2d3dcca0bebb855
OLD_JS=db488bd0dbf35271bbf7a2b56c0235abebd73ff5a235066aa5e1bc36c7a36210
OLD_CSS=306870322a7bfc8a7a71696873133ee87dddfae4750a8c6b4c3b00079f29ce56
OLD_VER='window.SIGN_VERSION = "1.14 closure banner lines'
NEW_VER='window.SIGN_VERSION = "1.15 week'"'"'s hours from the Clerk Hub, after 1.14 closure banner lines'

sum() { sha256sum "$1" 2>/dev/null | cut -d' ' -f1; }
for f in sign_status.py www/status.js www/status.css www/sign.js; do
  [ -f "$SIGN_DIR/$f" ] || { echo "Can't find $SIGN_DIR/$f - changed nothing."; exit 1; }
done

# already in place?
if [ "$(sum "$SIGN_DIR/sign_status.py")" = "$(sum files/sign_status.py)" ] &&
   [ "$(sum "$SIGN_DIR/www/status.js")" = "$(sum files/www/status.js)" ] &&
   [ "$(sum "$SIGN_DIR/www/status.css")" = "$(sum files/www/status.css)" ] &&
   grep -qF "$NEW_VER" "$SIGN_DIR/www/sign.js"; then
  echo "Sign 1.15 is already in place."
  exit 10
fi

# must be exactly 1.14
bad=""
[ "$(sum "$SIGN_DIR/sign_status.py")" = "$OLD_PY" ] || bad="$bad sign_status.py"
[ "$(sum "$SIGN_DIR/www/status.js")" = "$OLD_JS" ] || bad="$bad www/status.js"
[ "$(sum "$SIGN_DIR/www/status.css")" = "$OLD_CSS" ] || bad="$bad www/status.css"
[ "$(grep -cF "$OLD_VER" "$SIGN_DIR/www/sign.js")" = "1" ] || bad="$bad www/sign.js"
if [ -n "$bad" ]; then
  echo "These aren't the sign 1.14 files this update expects:$bad"
  echo "Changed nothing."
  exit 1
fi

# check the new code before anything changes
python3 -m py_compile files/sign_status.py
rm -rf files/__pycache__

for f in sign_status.py www/status.js www/status.css www/sign.js; do
  [ -f "$SIGN_DIR/$f.before-115" ] || cp -p "$SIGN_DIR/$f" "$SIGN_DIR/$f.before-115"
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
echo "Sign 1.15 installed: This week's hours page and hours-change banner."
exit 0
