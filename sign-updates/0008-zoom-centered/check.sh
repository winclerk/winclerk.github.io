#!/bin/bash
# After the update: the 1.20 files are in place.
set -uo pipefail
: "${SIGN_DIR:?SIGN_DIR not set}"
grep -q "1.20: the page area never widens" "$SIGN_DIR/www/status.css" || { echo "status.css isn't the 1.20 one"; exit 1; }
grep -q "1.20: the width comes from the slide" "$SIGN_DIR/www/sign.js" || { echo "sign.js isn't the 1.20 one"; exit 1; }
grep -q "zoomToPrint" "$SIGN_DIR/www/sign.js" || { echo "sign.js lost the 1.19 zoom"; exit 1; }
echo "Sign 1.20 files OK"
exit 0
