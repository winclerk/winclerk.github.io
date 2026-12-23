#!/bin/bash
# First automatic update: proves the sign can get an approved update from GitHub.
# It only reads; nothing on the sign changes.
set -euo pipefail
[ -f "$SIGN_DIR/www/sign.js" ] || { echo "Can't find the sign at $SIGN_DIR"; exit 1; }
VER="$(sed -n 's/.*SIGN_VERSION *= *"\([^"]*\)".*/\1/p' "$SIGN_DIR/www/sign.js" | head -n 1)"
echo "Automatic updates work. Sign folder: $SIGN_DIR"
echo "Sign page version: ${VER:-not marked}"
exit 0
