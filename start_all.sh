#!/usr/bin/env bash
# Start both Streamlit apps (main.py on 8501, app.py on provided port or 8502)
PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
PORT=${1:-8502}

# Start main
"$PROJECT_DIR/run_main.sh"
# Start app on PORT
"$PROJECT_DIR/run_app.sh" "$PORT"

echo "Launched main.py -> http://localhost:8501"
echo "Launched app.py -> http://localhost:$PORT"
