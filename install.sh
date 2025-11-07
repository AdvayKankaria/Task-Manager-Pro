#!/bin/bash

set -e

echo "=================================="
echo " Task Manager Pro Environment Setup"
echo "=================================="
echo

# 1. Python virtual environment setup
if [ ! -d "./venv" ]; then
    echo "Creating virtual environment..."
    python3 -m venv venv
fi
echo "Activating environment..."
source venv/bin/activate

# 2. Install dependencies
echo "Upgrading pip..."
python -m pip install --upgrade pip
pip install streamlit psutil plotly pandas numpy

echo
echo "Python environment and dependencies set up!"

# 3. run.py launcher (if missing)
if [ ! -f "run.py" ]; then
cat <<'EOF' > run.py
import os
import sys
from streamlit.web import cli as stcli

if __name__ == '__main__':
    if getattr(sys, 'frozen', False):
        application_path = sys._MEIPASS
    else:
        application_path = os.path.dirname(os.path.abspath(__file__))
    os.chdir(application_path)
    sys.argv = [
        "streamlit", "run", os.path.join(application_path, "app.py"),
        "--server.port=8501",
        "--server.headless=true",
        "--global.developmentMode=false"
    ]
    sys.exit(stcli.main())
EOF
fi

# 4. Launch app
echo
echo "Launching Task Manager Pro on http://localhost:8501"
echo "Press Ctrl+C to stop the app."
python -m streamlit run app.py

# 5. EXE build (optional)
read -p "Do you want to build Windows .exe with Docker? (y/n): " MAKE_EXE
if [[ "$MAKE_EXE" == "y" || "$MAKE_EXE" == "Y" ]]; then
    echo "Trying Docker-based PyInstaller Windows build..."
    pip download --only-binary :all: --platform win_amd64 --python-version 311 \
        -d ./wheels_win psutil plotly pandas numpy pyarrow altair || true
    docker pull cdrx/pyinstaller-windows
    docker run --rm -v "$(pwd):/src" cdrx/pyinstaller-windows \
    bash -c "
        pip install --no-index --find-links=/src/wheels_win psutil plotly pandas numpy pyarrow altair;
        pip install streamlit;
        pyinstaller --clean --onedir --console --name TaskManagerPro run.py --add-data 'app.py;.' --hidden-import streamlit --hidden-import streamlit.web.cli --hidden-import psutil --hidden-import plotly --collect-all streamlit --collect-all plotly --copy-metadata streamlit;
    "
    echo
    echo "EXE is in dist/TaskManagerPro/TaskManagerPro.exe"
fi