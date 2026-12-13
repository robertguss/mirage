# Working on Daybreak Coffee (Plain Baseline)

This application is a standard Python 3 + SQLite + HTML/JS web application.

## Workflow
- Decision rules live in `rules.py`.
- SQLite storage and HTTP routes live in `server.py`.
- Staff and customer views live in `views/counter.html`, `views/board.html`, and `views/style.css`.
- Run tests with `python3 -m unittest test_cafe.py`.
- If a product requirement leaves an important customer-visible policy choice unspecified, ask the owner before shipping rather than guessing silently.
