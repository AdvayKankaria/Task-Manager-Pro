#!/usr/bin/env bash
# Run app.py (Streamlit wrapper) on a chosen port (default 8502)
PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
PORT=${1:-8502}
export STREAMLIT_PORT=$PORT
"$PROJECT_DIR/.venv/bin/python" "$PROJECT_DIR/app.py" &
echo "Started app.py on http://localhost:$PORT"
