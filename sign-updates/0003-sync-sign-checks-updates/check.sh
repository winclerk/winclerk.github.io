#!/bin/bash
set -e
LIB="${SIGN_AU_LIB:-/usr/local/lib/winchester-sign-autoupdate}"
grep -q "autoupdate-request" "$SIGN_DIR/sign_refresh.py"
python3 -c "import ast,sys; ast.parse(open(sys.argv[1]).read())" "$SIGN_DIR/sign_refresh.py"
grep -q 'VERSION = "1.1"' "$LIB/sign_autoupdate.py"
echo "Sync sign now also checks for sign updates."
