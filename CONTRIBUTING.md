# Contributing

Thanks for contributing! A few simple guidelines to get started.

Local development

1. Setup a virtual environment and install deps:

```bash
./setup.sh
source .venv/bin/activate
```

2. Run the app:

```bash
./run_main.sh
```

Testing

- Quick syntax check:

```bash
.venv/bin/python -m py_compile main.py
```

- Run the integration smoke test (local only):

```bash
chmod +x integration_test.sh
./integration_test.sh
```

Pull requests

- Keep changes small and focused.
- Add tests for new helpers where possible.
- Ensure `py_compile` passes before opening a PR.
