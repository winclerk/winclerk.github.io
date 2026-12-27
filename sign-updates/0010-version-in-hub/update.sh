#!/bin/bash
# Sign 1.22 (Luke, Dec 27 2026): each check-in also tells the Clerk Hub which software version
# this sign runs, so the Hub can show it on the Window sign light. Nothing on the screen changes.
#   - adds sign_software.py (reads the version note in www/sign.js; changes nothing)
#   - adds a few lines to sign_checkin.py that put its answer in the check-in as "software"
#   - sign.js version note -> 1.22 (only that one line)
# Needs sign 1.21. Changes nothing if the files aren't the ones it expects. Backups: *.before-122.
# Undo (as admin):
#   cd ~/winchester-sign && for f in sign_checkin.py www/sign.js; do [ -f "$f.before-122" ] && cp "$f.before-122" "$f"; done && rm -f sign_software.py
set -euo pipefail
cd "$(dirname "$0")"
: "${SIGN_DIR:?SIGN_DIR not set}"
OLD_VER='window.SIGN_VERSION = "1.21 hours page 20 seconds, after 1.20'
NEW_VER='window.SIGN_VERSION = "1.22 software version on the Clerk Hub, after 1.21 hours page 20 seconds, after 1.20'

for f in sign_checkin.py www/sign.js; do
  [ -f "$SIGN_DIR/$f" ] || { echo "Can't find $SIGN_DIR/$f - changed nothing."; exit 1; }
done

# already in place?
if grep -q "import sign_software" "$SIGN_DIR/sign_checkin.py" &&
   grep -qF "$NEW_VER" "$SIGN_DIR/www/sign.js" &&
   cmp -s files/sign_software.py "$SIGN_DIR/sign_software.py"; then
  echo "Sign 1.22 is already in place."
  exit 10
fi

# must be exactly 1.21
if [ "$(grep -cF "$OLD_VER" "$SIGN_DIR/www/sign.js")" != "1" ]; then
  echo "www/sign.js isn't the sign 1.21 one this update expects. Changed nothing."
  exit 1
fi

# check the new code and make the new files before anything changes
python3 -c "import ast,sys; ast.parse(open(sys.argv[1]).read())" files/sign_software.py
new_checkin="$(mktemp)"; new_js="$(mktemp)"
trap 'rm -f "$new_checkin" "$new_js"' EXIT
python3 - "$SIGN_DIR/sign_checkin.py" "$new_checkin" <<'PY'
import ast, sys
src, out = sys.argv[1:3]
s = open(src, encoding="utf-8").read()
ANCHOR = "    report = build_report(name, now)\n"
HOOK = ANCHOR + '''    try:  # 1.22: which software version this sign runs, for the Clerk Hub (sign_software.py)
        import sign_software
        report["software"] = sign_software.info()
    except Exception as e:  # noqa: BLE001 - never stops the check-in
        log("software version not added: " + explain(e))
'''
if "import sign_software" in s:
    sys.exit("sign_checkin.py already has a sign_software hook - changed nothing.")
if s.count(ANCHOR) != 1 or "def explain(" not in s or "def log(" not in s:
    sys.exit("sign_checkin.py isn't the version this update expects - changed nothing.")
s = s.replace(ANCHOR, HOOK)
ast.parse(s)
open(out, "w", encoding="utf-8").write(s)
PY
python3 - "$SIGN_DIR/www/sign.js" "$new_js" "$OLD_VER" "$NEW_VER" <<'PY'
import sys
src, out, old, new = sys.argv[1:5]
s = open(src, encoding="utf-8").read()
if s.count(old) != 1:
    sys.exit("sign.js isn't the 1.21 one this update expects - changed nothing.")
open(out, "w", encoding="utf-8").write(s.replace(old, new))
PY

for f in sign_checkin.py www/sign.js; do
  [ -f "$SIGN_DIR/$f.before-122" ] || cp -p "$SIGN_DIR/$f" "$SIGN_DIR/$f.before-122"
done
install_over() {   # keep the file's owner and mode, replace its content in one step
  local src="$1" dst="$2" t
  t="$(mktemp "$dst.new.XXXXXX")"
  cat "$src" > "$t"
  chmod --reference="$dst" "$t"; chown --reference="$dst" "$t"
  mv -f "$t" "$dst"
}
t="$(mktemp "$SIGN_DIR/sign_software.py.new.XXXXXX")"
cat files/sign_software.py > "$t"
chmod 0644 "$t"; chown --reference="$SIGN_DIR/sign_checkin.py" "$t"
mv -f "$t" "$SIGN_DIR/sign_software.py"
install_over "$new_checkin" "$SIGN_DIR/sign_checkin.py"
install_over "$new_js" "$SIGN_DIR/www/sign.js"
# a check-in that runs all the time (not on a timer) needs a restart to load the new lines;
# restarting it doesn't touch the screen
if command -v systemctl >/dev/null 2>&1; then
  for u in $(systemctl list-units --type=service --state=running --plain --no-legend 2>/dev/null | awk '{print $1}' | grep -i 'checkin' || true); do
    systemctl restart "$u" && echo "Restarted $u so it uses the new check-in."
  done
fi
echo "Sign 1.22 installed: check-ins now include the software version."
exit 0
