# BrokeAF

A lightweight personal expense tracker built with **Flask** and **SQLite**. Log an expense in a few seconds, then see where your money went by category and date range, in rupees.

**Live demo: <https://brokeaf-production.up.railway.app/>**

To try it, register with any email and password (it doesn't need to be a real address). New accounts start with an empty dashboard: add a few expenses to see the stats, category breakdown and date filters fill in.

It runs on server-rendered Jinja templates and vanilla JavaScript, with no ORM and no front-end framework. It runs in production under gunicorn on Railway.

## Features

- **Accounts**: sign up, log in and log out, with Werkzeug password hashing and session auth
- **Profile dashboard**: account info, spending stats, category breakdown and recent expenses
- **Date filtering**: filter every section by a custom range or a preset such as the last 3 months
- **Add and edit expenses**: one shared, validated form for amount, category, date and an optional description
- **Delete expenses**: a confirmation page that summarises the expense before it's removed
- **Ownership checks**: you can only view, edit or delete your own expenses; anyone else's return a 404
- **Optional demo data**: by default, new accounts get about 50 realistic expenses over six months. Setting `SEED_DUMMY_EXPENSES=false` turns this off, as on the live demo
- **Security basics**: CSRF tokens on every POST form, parameterised SQL, SameSite session cookies and enforced foreign keys

## Quick start

```bash
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Open <http://localhost:5001>. On first run the app creates `expense_tracker.db` and a demo account:

| Email | Password |
|---|---|
| `demo@brokeaf.com` | `demo123` |

Set `SECRET_KEY` in your environment for anything beyond local development.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `SECRET_KEY` | `dev-only-insecure-key` | Signs session cookies and CSRF tokens. Always set it in production |
| `DATABASE_PATH` | `expense_tracker.db` | Where the SQLite file lives. Point it at a persistent volume in production |
| `SEED_DUMMY_EXPENSES` | `true` | Set to `false` to stop new accounts getting about 50 demo expenses |
| `PORT` | `8080` | Port gunicorn binds to (the dev server always uses 5001) |

## Deployment

The app is deployed on [Railway](https://railway.com):

- `railway.json` builds with Railpack and starts the app with `gunicorn app:app`, restarting it on failure.
- `gunicorn.conf.py` binds to `0.0.0.0:$PORT`, runs 2 workers and creates the database tables once before the workers start.
- SQLite needs a disk that survives redeploys. Attach a Railway volume and set `DATABASE_PATH` to a file on it, such as `/data/expense_tracker.db`.
- The demo account is only created by `python app.py`, so it doesn't exist in production. Visitors register their own account instead.
- `SEED_DUMMY_EXPENSES` is set to `false` on Railway, so new accounts there start with no expenses.

To run the production server locally:

```bash
gunicorn app:app            # serves on http://localhost:8080
```

## Running tests

```bash
python -m pytest            # full suite
python -m pytest tests/test_add_expense.py
python -m pytest -k "csrf"
```

Tests use a temporary database and switch off CSRF checks through the fixtures in `tests/conftest.py`.

## Project structure

```
app.py              # All routes (no blueprints)
database/db.py      # SQLite helpers and queries
templates/          # One Jinja template per page, all extending base.html
static/css/         # Global styles plus page-specific stylesheets
static/js/main.js   # Vanilla JS
tests/              # pytest suite, one file per feature
gunicorn.conf.py    # Production server config
railway.json        # Railway build and start settings
.claude/            # Claude Code specs, slash commands, subagents and skills
```

## How it's built

BrokeAF is built with [Claude Code](https://claude.com/claude-code) through a spec-driven workflow that lives in `.claude/`:

1. **`/create-spec`** creates a feature branch and writes a spec covering routes, validation rules, files to change and acceptance criteria.
2. The feature is implemented against the spec, following the rules in `CLAUDE.md`.
3. **`/test-feature`**: the `spec-test-writer` subagent writes pytest tests from the spec rather than the code, then `spec-test-runner` runs them and classifies each failure.
4. **`/code-review-feature`**: the quality and security reviewer subagents review the branch diff in parallel.
5. Fixes are committed, the PR is merged, and anything learned goes back into `CLAUDE.md`.

## Tech constraints

Flask only, SQLite only, vanilla JS only, and no new packages beyond `requirements.txt`. See `CLAUDE.md` for the full conventions.
