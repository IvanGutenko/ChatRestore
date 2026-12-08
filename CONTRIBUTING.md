# Contributing to ChatRestore

Contributions are welcome — especially new platform forensic modules, parser improvements, magic-byte signatures, and unit test fixtures!

## Local Development Setup

```bash
git clone https://github.com/IvanGutenko/ChatRestore.git
cd ChatRestore
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -v
```

## Guidelines

- Keep all code, docstrings, comments, and commit messages in **English**.
- Never commit real personal data, `.env`, `*.session*`, or `output/` artifacts; always use synthetic test fixtures.
- Add unit tests in `tests/` for any new parser, carver, or exporter behavior.
- Keep platform integrations strictly **read-only** and respectful of OS security boundaries.
