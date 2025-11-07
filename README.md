# Project

Run the Streamlit apps included in this folder.

Prerequisites
- Python 3.12 (virtualenv provided in `.venv`)
- Dependencies: `requirements.txt`

Start servers

Run `main.py` (port 8501):

```bash
./run_main.sh
```

Run `app.py` (default port 8502):

```bash
./run_app.sh 8502
```

To run on a different port for `app.py`:

```bash
./run_app.sh 8503
```

Stopping
- Use your system tools (ps/kill) or stop the terminals where the servers are running.
