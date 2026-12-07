"""Gunicorn config, picked up automatically from the working directory."""

import os

bind = f"0.0.0.0:{os.environ.get('PORT', '8080')}"
workers = 2


def on_starting(server):
    """Create the SQLite tables once, before any worker boots."""
    from database.db import init_db

    init_db()
