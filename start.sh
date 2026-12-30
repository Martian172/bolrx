#!/bin/sh
# For Mac and Linux.
set -e
cd "$(dirname "$0")"
[ -f .env ] || cp .env.example .env
ENVDIR="$HOME/.bolrx/python"
[ -x "$ENVDIR/bin/python" ] || python3 -m venv "$ENVDIR"
cmp -s requirements.txt "$ENVDIR/installed.txt" || { "$ENVDIR/bin/python" -m pip install -q -r requirements.txt && cp requirements.txt "$ENVDIR/installed.txt"; }
exec "$ENVDIR/bin/python" -m app
