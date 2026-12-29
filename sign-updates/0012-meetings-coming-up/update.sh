#!/bin/bash
# Sign 1.24 (Luke, Dec 28 2026): a "Meetings coming up" page in the rotation (Luke's pick A):
# meetings on the Clerk's Outlook calendar that have no agenda posted yet, up to six on one list,
# soonest first, each with an "Agenda not posted yet" tag. The records portal's sync lists them in
# public/calendar-meetings.json; sign_status.py reads that small file on the same schedule as the
# Clerk Hub notes and puts them in status.json. While that list is empty (no Outlook calendar is
# read yet), the sign looks exactly as before. Footer: "Meetings coming up" while the page is up.
#   - sign_status.py, www/status.js, www/status.css: replaced (new code is added; nothing else changes)
#   - www/sign.js: the version note -> 1.24 and two small footer lines (sign_js_edits.json)
# Needs sign 1.23. Changes nothing if the files aren't the ones it expects. Backups: *.before-124.
# Undo (as admin):
#   cd ~/winchester-sign && for f in sign_status.py www/status.js www/status.css www/sign.js; do [ -f "$f.before-124" ] && cp "$f.before-124" "$f"; done && sudo reboot
set -euo pipefail
cd "$(dirname "$0")"
: "${SIGN_DIR:?SIGN_DIR not set}"
OLD_PY=8318c88ff0c2a79dc9fd10350b0d091ed9d352e74da9dfb761b7dc43ebe2124d
OLD_JS=11f0ec99141a2e8a777fde70230cf1f1313fe15cedc2143f5d5554b7169226c9
OLD_CSS=433a6838633ace8814b5f7769ecb34739b4fc996a9b22d5466fb409d8e44ffac
NEW_VER='window.SIGN_VERSION = "1.24 meetings coming up page, after 1.23'

sum() { sha256sum "$1" 2>/dev/null | cut -d' ' -f1; }
for f in sign_status.py www/status.js www/status.css www/sign.js; do
  [ -f "$SIGN_DIR/$f" ] || { echo "Can't find $SIGN_DIR/$f - changed nothing."; exit 1; }
done

# already in place?
if [ "$(sum "$SIGN_DIR/sign_status.py")" = "$(sum files/sign_status.py)" ] &&
   [ "$(sum "$SIGN_DIR/www/status.js")" = "$(sum files/www/status.js)" ] &&
   [ "$(sum "$SIGN_DIR/www/status.css")" = "$(sum files/www/status.css)" ] &&
   grep -qF "$NEW_VER" "$SIGN_DIR/www/sign.js"; then
  echo "Sign 1.24 is already in place."
  exit 10
fi

# must be exactly 1.23
bad=""
[ "$(sum "$SIGN_DIR/sign_status.py")" = "$OLD_PY" ] || bad="$bad sign_status.py"
[ "$(sum "$SIGN_DIR/www/status.js")" = "$OLD_JS" ] || bad="$bad www/status.js"
[ "$(sum "$SIGN_DIR/www/status.css")" = "$OLD_CSS" ] || bad="$bad www/status.css"
if [ -n "$bad" ]; then
  echo "These aren't the sign 1.23 files this update expects:$bad"
  echo "Changed nothing."
  exit 1
fi

# check the new code and make the new sign.js before anything changes
python3 -m py_compile files/sign_status.py
rm -rf files/__pycache__
tmp="$(mktemp)"
trap 'rm -f "$tmp"' EXIT
python3 - "$SIGN_DIR/www/sign.js" "$tmp" files/sign_js_edits.json <<'PY'
import json, sys
src, out, edits = sys.argv[1:4]
s = open(src, encoding="utf-8").read()
for old, new in json.load(open(edits, encoding="utf-8"))["edits"]:
    if s.count(old) != 1:
        sys.exit("sign.js isn't the 1.23 one this update expects - changed nothing.")
    s = s.replace(old, new)
open(out, "w", encoding="utf-8").write(s)
PY

for f in sign_status.py www/status.js www/status.css www/sign.js; do
  [ -f "$SIGN_DIR/$f.before-124" ] || cp -p "$SIGN_DIR/$f" "$SIGN_DIR/$f.before-124"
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
install_over "$tmp" "$SIGN_DIR/www/sign.js"

# write status.json once now with the new code, as the sign's user
${AS_USER:-} python3 "$SIGN_DIR/sign_status.py" >/dev/null 2>&1 || true
echo "Sign 1.24 installed: Meetings coming up page (shows only when the portal lists such meetings)."
exit 0
