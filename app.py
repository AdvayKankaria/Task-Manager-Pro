import os
import sys
from streamlit.web import cli as stcli

if __name__ == '__main__':
    if getattr(sys, 'frozen', False):
        application_path = sys._MEIPASS
    else:
        application_path = os.path.dirname(os.path.abspath(__file__))
    os.chdir(application_path)
    # Allow overriding port via STREAMLIT_PORT or PORT env var; default to 8501
    port = int(os.environ.get("STREAMLIT_PORT", os.environ.get("PORT", "8501")))
    sys.argv = [
        "streamlit", "run", os.path.join(application_path, "app.py"),
        f"--server.port={port}",
        "--server.headless=true",
        "--global.developmentMode=false"
    ]
    sys.exit(stcli.main())