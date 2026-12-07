from datetime import date, timedelta

import pytest

from app import app as flask_app
from database.db import create_user, get_db, init_db

TEST_EMAIL = "tester@example.com"
TEST_PASSWORD = "secret123"


# ------------------------------------------------------------------ #
# Plain helpers — import with `from conftest import ...`              #
# ------------------------------------------------------------------ #


def default_expense_date():
    """Ten days ago, computed per call so runs crossing midnight stay right."""
    return (date.today() - timedelta(days=10)).isoformat()


def insert_expense(
    owner_id,
    amount=12.5,
    category="Food",
    expense_date=None,
    description="Original note",
):
    conn = get_db()
    try:
        cur = conn.execute(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            (
                owner_id,
                amount,
                category,
                expense_date or default_expense_date(),
                description,
            ),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def fetch_row(expense_id):
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT * FROM expenses WHERE id = ?", (expense_id,)
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


# ------------------------------------------------------------------ #
# Fixtures                                                            #
# ------------------------------------------------------------------ #


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr("database.db.DB_PATH", str(tmp_path / "test.db"))
    init_db()
    monkeypatch.setitem(flask_app.config, "TESTING", True)
    # CSRF is exercised explicitly in tests that opt in; off by default so
    # tests can POST forms directly.
    monkeypatch.setitem(flask_app.config, "CSRF_ENABLED", False)
    yield flask_app


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def user_id(app):
    return create_user("Tester", TEST_EMAIL, TEST_PASSWORD)


@pytest.fixture
def auth_client(client, user_id):
    client.post("/login", data={"email": TEST_EMAIL, "password": TEST_PASSWORD})
    return client
