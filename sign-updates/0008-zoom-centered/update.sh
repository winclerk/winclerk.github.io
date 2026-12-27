#!/bin/bash
# Sign 1.20 (Luke, Dec 26 2026): a document zoomed to its printed part (1.19) ran off the right
# edge of the screen, with more border showing on the left. The page area measured itself, and it
# widens to fit what is in it, so each measurement made the page a little wider. Now the width
# comes from the slide, and the page area can't widen past the screen. Nothing else changes.
# Needs sign 1.19. Changes nothing if the files aren't the 1.19 ones. Backups: *.before-120.
# Undo (as admin):
#   cd ~/winchester-sign && for f in www/status.css www/sign.js; do [ -f "$f.before-120" ] && cp "$f.before-120" "$f"; done && sudo reboot
set -euo pipefail
cd "$(dirname "$0")"
: "${SIGN_DIR:?SIGN_DIR not set}"
OLD_CSS=e59f19d2e9e4029e7e145b112d3a82963e07dc03e4afe3a477a6be5e5201812a
OLD_VER='window.SIGN_VERSION = "1.19 hours page redrawn, documents zoomed to the printed part, after 1.18'
NEW_VER='window.SIGN_VERSION = "1.20 zoomed documents centered, after 1.19'

sum() { sha256sum "$1" 2>/dev/null | cut -d' ' -f1; }
for f in www/status.css www/sign.js; do
  [ -f "$SIGN_DIR/$f" ] || { echo "Can't find $SIGN_DIR/$f - changed nothing."; exit 1; }
done

# already in place?
if [ "$(sum "$SIGN_DIR/www/status.css")" = "$(sum files/www/status.css)" ] && grep -qF "$NEW_VER" "$SIGN_DIR/www/sign.js"; then
  echo "Sign 1.20 is already in place."
  exit 10
fi

# must be exactly 1.19
bad=""
[ "$(sum "$SIGN_DIR/www/status.css")" = "$OLD_CSS" ] || bad="$bad www/status.css"
[ "$(grep -cF "$OLD_VER" "$SIGN_DIR/www/sign.js")" = "1" ] || bad="$bad www/sign.js"
if [ -n "$bad" ]; then
  echo "These aren't the sign 1.19 files this update expects:$bad"
  echo "Changed nothing."
  exit 1
fi

# make the new sign.js before anything changes
tmp="$(mktemp)"
python3 - "$SIGN_DIR/www/sign.js" "$tmp" files/sign_js_edits.json <<'PY'
import json, sys
src, out, edits = sys.argv[1:4]
s = open(src, encoding="utf-8").read()
for old, new in json.load(open(edits, encoding="utf-8"))["edits"]:
    if s.count(old) != 1:
        sys.exit("sign.js isn't the 1.19 one this update expects - changed nothing.")
    s = s.replace(old, new)
open(out, "w", encoding="utf-8").write(s)
PY

for f in www/status.css www/sign.js; do
  [ -f "$SIGN_DIR/$f.before-120" ] || cp -p "$SIGN_DIR/$f" "$SIGN_DIR/$f.before-120"
done
install_over() {   # keep the file's owner and mode, replace its content in one step
  local src="$1" dst="$2" t
  t="$(mktemp "$dst.new.XXXXXX")"
  cat "$src" > "$t"
  chmod --reference="$dst" "$t"; chown --reference="$dst" "$t"
  mv -f "$t" "$dst"
}
install_over files/www/status.css "$SIGN_DIR/www/status.css"
install_over "$tmp" "$SIGN_DIR/www/sign.js"; rm -f "$tmp"
echo "Sign 1.20 installed: zoomed documents centered."
exit 0
