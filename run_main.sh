#!/usr/bin/env bash
# Run main.py (Streamlit) on port 8501 using the project's venv
PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
"$PROJECT_DIR/.venv/bin/python" -m streamlit run "$PROJECT_DIR/main.py" --server.port=8501 &
echo "Started main.py on http://localhost:8501"
