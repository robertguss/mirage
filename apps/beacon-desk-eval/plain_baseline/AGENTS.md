# Beacon Desk — Agent Tooling Reference

This repository is a small student stipend and refund triage web app:
- `rules.py`: Pure Python claim triage and budget rules.
- `server.py`: Python stdlib HTTP server + SQLite persistence (`beacon.db`).
- `views/desk.html`: Staff dashboard HTML/JS view.
- `test_desk.py`: Python `unittest` verification suite.

## Available Verification Commands

- `python3 -m unittest discover -s . -p "test_*.py" -v`: Run unit and HTTP integration tests.
- `python3 server.py --port 8091 --db beacon.db`: Run the local HTTP server.
