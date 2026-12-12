#!/usr/bin/env sh
# One-click start for the Australian Historical Mysteries Harness GUI.
#
#   ./start.sh                 # http://127.0.0.1:8765
#   ./start.sh --port 9000      # another port
#   ./start.sh --no-browser    # do not try to open a browser
#
# Uses .venv/bin/python when present, else $PYTHON or python3.
set -eu
cd "$(dirname "$0")"
if [ -x .venv/bin/python ]; then
    PYTHON_BIN=.venv/bin/python
else
    PYTHON_BIN="${PYTHON:-python3}"
fi
exec "$PYTHON_BIN" -m src.gui "$@"
