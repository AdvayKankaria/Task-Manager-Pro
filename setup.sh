#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
PY=python3
VENV_DIR=.venv
if [ ! -x "$PY" ]; then
  echo "python3 not found in PATH; please install Python 3.10+"
  exit 1
fi
if [ ! -d "$VENV_DIR" ]; then
  echo "Creating virtualenv in $VENV_DIR..."
  $PY -m venv "$VENV_DIR"
fi
# activate and install
# shellcheck disable=SC1091
source "$VENV_DIR/bin/activate"
pip install --upgrade pip
if [ -f requirements.txt ]; then
  pip install -r requirements.txt
else
  echo "requirements.txt not found"
fi

echo "Setup complete. Activate with: source $VENV_DIR/bin/activate"
