import re
from datetime import date, timedelta

import pytest

from database.db import CATEGORIES, create_user, get_db

# `user_id` and `auth_client` fixtures come from tests/conftest.py.

ORIGINAL_DATE = (date.today() - timedelta(days=10)).isoformat()


def valid_form(**overrides):
    data = {
        "amount": "99.99",
        "category": "Bills",
        "date": date.today().isoformat(),
        "description": "Updated note",
    }
    data.update(overrides)
    return data


def insert_expense(
    owner_id,
    amount=12.5,
    category="Food",
    expense_date=ORIGINAL_DATE,
    description="Original note",
):
    conn = get_db()
    try:
        cur = conn.execute(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            (owner_id, amount, category, expense_date, description),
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


def edit_url(expense_id):
    return f"/expenses/{expense_id}/edit"


@pytest.fixture
def expense_id(user_id):
    return insert_expense(user_id)


@pytest.fixture
def other_expense_id(app):
    other_id = create_user("Other", "other@example.com", "pw123456")
    return insert_expense(
        other_id,
        amount=77.0,
        category="Travel",
        description="Other user's secret",
    )


class TestAuthGuard:
    def test_get_logged_out_redirects_to_login(self, client, expense_id):
        response = client.get(edit_url(expense_id))
        assert response.status_code == 302
        assert "/login" in response.headers["Location"]

    def test_post_logged_out_redirects_and_changes_nothing(self, client, expense_id):
        before = fetch_row(expense_id)
        response = client.post(edit_url(expense_id), data=valid_form())
        assert response.status_code == 302
        assert "/login" in response.headers["Location"]
        assert fetch_row(expense_id) == before


class TestGetForm:
    def test_get_own_expense_returns_200(self, auth_client, expense_id):
        assert auth_client.get(edit_url(expense_id)).status_code == 200

    def test_get_shows_edit_heading(self, auth_client, expense_id):
        response = auth_client.get(edit_url(expense_id))
        assert b"Edit expense" in response.data

    def test_get_prefills_amount_with_two_decimals(self, auth_client, user_id):
        eid = insert_expense(user_id, amount=12.5)
        response = auth_client.get(edit_url(eid))
        assert b'value="12.50"' in response.data

    def test_get_prefills_whole_amount_with_two_decimals(self, auth_client, user_id):
        eid = insert_expense(user_id, amount=40)
        response = auth_client.get(edit_url(eid))
        assert b'value="40.00"' in response.data

    def test_get_prefills_date(self, auth_client, expense_id):
        response = auth_client.get(edit_url(expense_id))
        assert f'value="{ORIGINAL_DATE}"'.encode() in response.data

    def test_get_prefills_description(self, auth_client, expense_id):
        response = auth_client.get(edit_url(expense_id))
        assert b"Original note" in response.data

    def test_get_selects_stored_category(self, auth_client, user_id):
        eid = insert_expense(user_id, category="Health")
        html = auth_client.get(edit_url(eid)).get_data(as_text=True)
        options = re.findall(r"<option\b[^>]*>", html)
        selected = [o for o in options if "selected" in o]
        assert any("Health" in o for o in selected), selected
        assert not any("Food" in o for o in selected), selected

    def test_get_lists_all_categories(self, auth_client, expense_id):
        response = auth_client.get(edit_url(expense_id))
        for category in CATEGORIES:
            assert category.encode() in response.data, category

    def test_get_null_description_renders_empty(self, auth_client, user_id):
        eid = insert_expense(user_id, description=None)
        response = auth_client.get(edit_url(eid))
        assert response.status_code == 200
        assert b"None" not in response.data

    def test_get_has_no_error_banner(self, auth_client, expense_id):
        response = auth_client.get(edit_url(expense_id))
        assert b"auth-error" not in response.data

    def test_get_form_posts_to_edit_url_and_has_save_and_cancel(
        self, auth_client, expense_id
    ):
        response = auth_client.get(edit_url(expense_id))
        assert f'action="{edit_url(expense_id)}"'.encode() in response.data
        assert b"Save changes" in response.data
        assert b"Cancel" in response.data
        assert b'href="/profile"' in response.data


class TestValidPost:
    def test_valid_post_redirects_to_profile(self, auth_client, expense_id):
        response = auth_client.post(edit_url(expense_id), data=valid_form())
        assert response.status_code == 302
        assert response.headers["Location"].endswith("/profile")

    def test_valid_post_updates_row(self, auth_client, expense_id):
        auth_client.post(edit_url(expense_id), data=valid_form())
        row = fetch_row(expense_id)
        assert row["amount"] == 99.99
        assert row["category"] == "Bills"
        assert row["date"] == date.today().isoformat()
        assert row["description"] == "Updated note"

    def test_valid_post_keeps_id_user_id_and_created_at(
        self, auth_client, expense_id, user_id
    ):
        before = fetch_row(expense_id)
        auth_client.post(edit_url(expense_id), data=valid_form())
        after = fetch_row(expense_id)
        assert after["id"] == before["id"] == expense_id
        assert after["user_id"] == before["user_id"] == user_id
        assert after["created_at"] == before["created_at"]

    def test_valid_post_does_not_create_new_rows(self, auth_client, expense_id):
        auth_client.post(edit_url(expense_id), data=valid_form())
        conn = get_db()
        try:
            count = conn.execute("SELECT COUNT(*) FROM expenses").fetchone()[0]
        finally:
            conn.close()
        assert count == 1

    def test_post_only_changes_target_expense(self, auth_client, user_id, expense_id):
        sibling = insert_expense(user_id, amount=5.0, description="Sibling")
        before = fetch_row(sibling)
        auth_client.post(edit_url(expense_id), data=valid_form())
        assert fetch_row(sibling) == before

    def test_profile_shows_new_values(self, auth_client, expense_id):
        auth_client.post(
            edit_url(expense_id), data=valid_form(description="Brand new text")
        )
        response = auth_client.get("/profile")
        assert response.status_code == 200
        assert b"Brand new text" in response.data
        assert b"Original note" not in response.data
        assert "₹99.99".encode() in response.data

    def test_profile_totals_reflect_change(self, auth_client, expense_id):
        auth_client.post(edit_url(expense_id), data=valid_form(amount="250.00"))
        response = auth_client.get("/profile")
        assert "₹250".encode() in response.data

    @pytest.mark.parametrize("blank", ["", "   "])
    def test_blank_description_stored_as_null(self, auth_client, expense_id, blank):
        response = auth_client.post(
            edit_url(expense_id), data=valid_form(description=blank)
        )
        assert response.status_code == 302
        assert fetch_row(expense_id)["description"] is None

    def test_missing_description_field_stored_as_null(self, auth_client, expense_id):
        data = valid_form()
        del data["description"]
        auth_client.post(edit_url(expense_id), data=data)
        assert fetch_row(expense_id)["description"] is None

    def test_cleared_description_shows_dash_on_profile(self, auth_client, expense_id):
        auth_client.post(edit_url(expense_id), data=valid_form(description=""))
        response = auth_client.get("/profile")
        assert "—".encode() in response.data
        assert b"Original note" not in response.data

    def test_description_whitespace_stripped(self, auth_client, expense_id):
        auth_client.post(
            edit_url(expense_id), data=valid_form(description="  trimmed  ")
        )
        assert fetch_row(expense_id)["description"] == "trimmed"

    def test_description_200_chars_accepted(self, auth_client, expense_id):
        desc = "a" * 200
        response = auth_client.post(
            edit_url(expense_id), data=valid_form(description=desc)
        )
        assert response.status_code == 302
        assert fetch_row(expense_id)["description"] == desc

    def test_amount_rounded_to_two_decimals(self, auth_client, expense_id):
        auth_client.post(edit_url(expense_id), data=valid_form(amount="12.345"))
        assert fetch_row(expense_id)["amount"] == 12.35

    def test_amount_at_maximum_accepted(self, auth_client, expense_id):
        response = auth_client.post(
            edit_url(expense_id), data=valid_form(amount="10000000")
        )
        assert response.status_code == 302
        assert fetch_row(expense_id)["amount"] == 10000000

    @pytest.mark.parametrize("category", CATEGORIES)
    def test_every_category_accepted(self, auth_client, expense_id, category):
        response = auth_client.post(
            edit_url(expense_id), data=valid_form(category=category)
        )
        assert response.status_code == 302
        assert fetch_row(expense_id)["category"] == category

    def test_sql_injection_description_stored_as_text(self, auth_client, expense_id):
        evil = "x'); DROP TABLE expenses;--"
        auth_client.post(edit_url(expense_id), data=valid_form(description=evil))
        assert fetch_row(expense_id)["description"] == evil


class TestOwnership:
    def test_get_other_users_expense_returns_404(self, auth_client, other_expense_id):
        response = auth_client.get(edit_url(other_expense_id))
        assert response.status_code == 404
        assert b"Other user's secret" not in response.data

    def test_post_valid_form_other_users_expense_returns_404_and_unchanged(
        self, auth_client, other_expense_id
    ):
        before = fetch_row(other_expense_id)
        response = auth_client.post(edit_url(other_expense_id), data=valid_form())
        assert response.status_code == 404
        assert fetch_row(other_expense_id) == before

    def test_post_invalid_form_other_users_expense_returns_404_not_400(
        self, auth_client, other_expense_id
    ):
        before = fetch_row(other_expense_id)
        response = auth_client.post(
            edit_url(other_expense_id), data=valid_form(amount="abc")
        )
        assert response.status_code == 404
        assert fetch_row(other_expense_id) == before

    def test_other_user_cannot_edit_my_expense(self, app, expense_id):
        create_user("Other", "other@example.com", "pw123456")
        other = app.test_client()
        other.post(
            "/login", data={"email": "other@example.com", "password": "pw123456"}
        )
        before = fetch_row(expense_id)
        assert other.get(edit_url(expense_id)).status_code == 404
        assert other.post(edit_url(expense_id), data=valid_form()).status_code == 404
        assert fetch_row(expense_id) == before

    def test_get_nonexistent_id_returns_404(self, auth_client):
        assert auth_client.get("/expenses/999999/edit").status_code == 404

    def test_post_nonexistent_id_returns_404(self, auth_client):
        response = auth_client.post("/expenses/999999/edit", data=valid_form())
        assert response.status_code == 404

    @pytest.mark.parametrize("bad_id", ["abc", "1.5", "-1x", "1;DROP"])
    def test_non_integer_id_returns_404(self, auth_client, bad_id):
        assert auth_client.get(f"/expenses/{bad_id}/edit").status_code == 404
        response = auth_client.post(f"/expenses/{bad_id}/edit", data=valid_form())
        assert response.status_code == 404


INVALID_CASES = [
    ("amount", "0", "Amount must be greater than zero"),
    ("amount", "-5", "Amount must be greater than zero"),
    ("amount", "abc", "Enter a valid amount"),
    ("amount", "", "Enter a valid amount"),
    ("amount", "10000000.01", "Amount must be 10,000,000 or less"),
    ("category", "Groceries", "Choose a valid category"),
    ("category", "", "Choose a valid category"),
    ("date", "", "Enter a valid date"),
    ("date", "not-a-date", "Enter a valid date"),
    ("date", "27/11/2024", "Enter a valid date"),
    ("description", "a" * 201, "Description must be 200 characters or fewer"),
]


class TestInvalidPost:
    @pytest.mark.parametrize("field,value,message", INVALID_CASES)
    def test_invalid_value_returns_400_with_message_and_row_unchanged(
        self, auth_client, expense_id, field, value, message
    ):
        before = fetch_row(expense_id)
        response = auth_client.post(
            edit_url(expense_id), data=valid_form(**{field: value})
        )
        assert response.status_code == 400
        assert message.encode() in response.data
        assert fetch_row(expense_id) == before

    @pytest.mark.parametrize(
        "field,message",
        [
            ("amount", "Enter a valid amount"),
            ("category", "Choose a valid category"),
            ("date", "Enter a valid date"),
        ],
    )
    def test_missing_field_returns_400(self, auth_client, expense_id, field, message):
        before = fetch_row(expense_id)
        data = valid_form()
        del data[field]
        response = auth_client.post(edit_url(expense_id), data=data)
        assert response.status_code == 400
        assert message.encode() in response.data
        assert fetch_row(expense_id) == before

    def test_future_date_returns_400(self, auth_client, expense_id):
        before = fetch_row(expense_id)
        future = (date.today() + timedelta(days=1)).isoformat()
        response = auth_client.post(edit_url(expense_id), data=valid_form(date=future))
        assert response.status_code == 400
        assert b"Date cannot be in the future" in response.data
        assert fetch_row(expense_id) == before

    def test_error_page_lists_categories(self, auth_client, expense_id):
        response = auth_client.post(edit_url(expense_id), data=valid_form(amount="abc"))
        assert response.status_code == 400
        for category in CATEGORIES:
            assert category.encode() in response.data


class TestRefillAfterError:
    def test_submitted_values_shown_not_stored_ones(self, auth_client, expense_id):
        response = auth_client.post(
            edit_url(expense_id),
            data=valid_form(
                amount="abc", description="Keep me please", category="Bills"
            ),
        )
        assert response.status_code == 400
        assert b"abc" in response.data
        assert b"Keep me please" in response.data
        assert b"Original note" not in response.data

    def test_submitted_category_is_selected(self, auth_client, expense_id):
        response = auth_client.post(
            edit_url(expense_id), data=valid_form(amount="-1", category="Shopping")
        )
        assert response.status_code == 400
        html = response.get_data(as_text=True)
        options = re.findall(r"<option\b[^>]*>", html)
        selected = [o for o in options if "selected" in o]
        assert any("Shopping" in o for o in selected), selected
        assert not any("Food" in o for o in selected), selected

    def test_submitted_date_is_refilled(self, auth_client, expense_id):
        other_date = (date.today() - timedelta(days=3)).isoformat()
        response = auth_client.post(
            edit_url(expense_id), data=valid_form(date=other_date, amount="abc")
        )
        assert response.status_code == 400
        assert other_date.encode() in response.data

    def test_script_description_is_escaped_on_rerender(self, auth_client, expense_id):
        evil = "<script>alert(1)</script>"
        response = auth_client.post(
            edit_url(expense_id), data=valid_form(amount="abc", description=evil)
        )
        assert response.status_code == 400
        assert evil.encode() not in response.data
        assert b"&lt;script&gt;" in response.data


class TestIgnoredBodyFields:
    def test_user_id_in_body_is_ignored(self, auth_client, expense_id, user_id):
        other_id = create_user("Other", "other@example.com", "pw123456")
        response = auth_client.post(
            edit_url(expense_id), data=valid_form(user_id=str(other_id))
        )
        assert response.status_code == 302
        row = fetch_row(expense_id)
        assert row["user_id"] == user_id
        assert row["amount"] == 99.99

    def test_id_in_body_is_ignored(self, auth_client, user_id, expense_id):
        sibling = insert_expense(user_id, amount=5.0, description="Sibling")
        before = fetch_row(sibling)
        response = auth_client.post(
            edit_url(expense_id), data=valid_form(id=str(sibling))
        )
        assert response.status_code == 302
        assert fetch_row(sibling) == before
        assert fetch_row(expense_id)["amount"] == 99.99


class TestCsrf:
    @pytest.fixture
    def csrf_on(self, app, monkeypatch):
        monkeypatch.setitem(app.config, "CSRF_ENABLED", True)

    def _token(self, client, expense_id):
        client.get(edit_url(expense_id))
        with client.session_transaction() as sess:
            return sess["csrf_token"]

    def test_form_renders_csrf_token(self, auth_client, expense_id, csrf_on):
        token = self._token(auth_client, expense_id)
        response = auth_client.get(edit_url(expense_id))
        assert f'name="csrf_token" value="{token}"'.encode() in response.data

    def test_post_without_token_returns_400_and_row_unchanged(
        self, auth_client, expense_id, csrf_on
    ):
        before = fetch_row(expense_id)
        response = auth_client.post(edit_url(expense_id), data=valid_form())
        assert response.status_code == 400
        assert fetch_row(expense_id) == before

    def test_post_with_wrong_token_returns_400(self, auth_client, expense_id, csrf_on):
        self._token(auth_client, expense_id)
        before = fetch_row(expense_id)
        response = auth_client.post(
            edit_url(expense_id), data=valid_form(csrf_token="nope")
        )
        assert response.status_code == 400
        assert fetch_row(expense_id) == before

    def test_post_with_valid_token_succeeds(self, auth_client, expense_id, csrf_on):
        token = self._token(auth_client, expense_id)
        response = auth_client.post(
            edit_url(expense_id), data=valid_form(csrf_token=token)
        )
        assert response.status_code == 302
        assert fetch_row(expense_id)["amount"] == 99.99


class TestProfileEditLink:
    def test_each_recent_expense_has_edit_link(self, auth_client, user_id):
        ids = [
            insert_expense(user_id, description="First"),
            insert_expense(user_id, description="Second"),
            insert_expense(user_id, description="Third"),
        ]
        response = auth_client.get("/profile")
        assert response.status_code == 200
        for eid in ids:
            assert f'href="/expenses/{eid}/edit"'.encode() in response.data, eid

    def test_profile_has_no_delete_link(self, auth_client, expense_id):
        response = auth_client.get("/profile")
        assert f"/expenses/{expense_id}/delete".encode() not in response.data

    def test_profile_does_not_link_other_users_expense(
        self, auth_client, expense_id, other_expense_id
    ):
        response = auth_client.get("/profile")
        assert f'href="/expenses/{expense_id}/edit"'.encode() in response.data
        assert f'href="/expenses/{other_expense_id}/edit"'.encode() not in (
            response.data
        )


class TestStubsUntouched:
    def test_delete_stub_still_placeholder(self, client):
        response = client.get("/expenses/1/delete")
        assert response.status_code == 200
        assert b"coming in Step 9" in response.data
