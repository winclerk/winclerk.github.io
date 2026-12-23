#!/bin/bash
# Sign 1.16: holiday icons and line limits on the closure and hours banners (Luke, Dec 23 2026).
#   - A large, faded, still icon on the right of the closure and hours banners (layout B), one per
#     holiday (gift for Christmas, party popper for New Year's, heart and handshake for Martin Luther
#     King Jr. Day, columned building for Presidents' Day, ribbon for Memorial Day, star for
#     Juneteenth, flag for Independence Day and Veterans Day, hammer for Labor Day, sailboat for
#     Columbus Day, ghost for Halloween, wheat for Thanksgiving), a storm cloud for weather, a
#     calendar with an X for other closures and a clock for changed hours. The beating dot, the gold
#     edge and the light sweep are unchanged.
#   - Line limits so every line fits beside the icon: top line 30 characters, date and reason line
#     34, detail lines 45. A reason that doesn't fit beside the date gets its own line; a span of
#     days and long detail lines use short dates (Wed, Sep 22); office and phone hours split onto two
#     lines when long. A line still too wide is shrunk a little on the sign.
# Needs sign 1.15. Changes nothing if the files aren't the 1.15 ones. Backups: *.before-116.
# Undo (as admin):
#   cd ~/winchester-sign && for f in sign_status.py www/status.js www/status.css www/sign.js; do [ -f "$f.before-116" ] && cp "$f.before-116" "$f"; done && sudo reboot
set -euo pipefail
cd "$(dirname "$0")"
: "${SIGN_DIR:?SIGN_DIR not set}"
OLD_PY=d88a2a6d1e8ba818bf758ebcdbfbe101da0d4d7fd830eeb9fea2f1e3b3fd90b4
OLD_JS=0213d76b57667ddc549f4613f2c407fa1f5884f8c7f4f2023667b765509f7db3
OLD_CSS=4c1c85900675d4a36fce3c593968b12da12a7339475653a3f947291dd1937be3
OLD_VER='window.SIGN_VERSION = "1.15 week'"'"'s hours from the Clerk Hub'
NEW_VER='window.SIGN_VERSION = "1.16 holiday icons and line limits, after 1.15 week'"'"'s hours from the Clerk Hub'

sum() { sha256sum "$1" 2>/dev/null | cut -d' ' -f1; }
for f in sign_status.py www/status.js www/status.css www/sign.js; do
  [ -f "$SIGN_DIR/$f" ] || { echo "Can't find $SIGN_DIR/$f - changed nothing."; exit 1; }
done

# already in place?
if [ "$(sum "$SIGN_DIR/sign_status.py")" = "$(sum files/sign_status.py)" ] &&
   [ "$(sum "$SIGN_DIR/www/status.js")" = "$(sum files/www/status.js)" ] &&
   [ "$(sum "$SIGN_DIR/www/status.css")" = "$(sum files/www/status.css)" ] &&
   grep -qF "$NEW_VER" "$SIGN_DIR/www/sign.js"; then
  echo "Sign 1.16 is already in place."
  exit 10
fi

# must be exactly 1.15
bad=""
[ "$(sum "$SIGN_DIR/sign_status.py")" = "$OLD_PY" ] || bad="$bad sign_status.py"
[ "$(sum "$SIGN_DIR/www/status.js")" = "$OLD_JS" ] || bad="$bad www/status.js"
[ "$(sum "$SIGN_DIR/www/status.css")" = "$OLD_CSS" ] || bad="$bad www/status.css"
[ "$(grep -cF "$OLD_VER" "$SIGN_DIR/www/sign.js")" = "1" ] || bad="$bad www/sign.js"
if [ -n "$bad" ]; then
  echo "These aren't the sign 1.15 files this update expects:$bad"
  echo "Changed nothing."
  exit 1
fi

# check the new code before anything changes
python3 -m py_compile files/sign_status.py
rm -rf files/__pycache__

for f in sign_status.py www/status.js www/status.css www/sign.js; do
  [ -f "$SIGN_DIR/$f.before-116" ] || cp -p "$SIGN_DIR/$f" "$SIGN_DIR/$f.before-116"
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
echo "Sign 1.16 installed: holiday icons and line limits on the banners."
exit 0
