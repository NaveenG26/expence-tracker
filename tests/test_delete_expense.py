import re

import pytest

import app as app_module
from conftest import fetch_row, insert_expense
from database.db import (
    create_user,
    delete_expense_by_id,
    get_category_breakdown,
    get_db,
    get_expense_summary,
    get_recent_expenses,
)

# Fixtures (`user_id`, `auth_client`) and the insert_expense / fetch_row
# helpers live in tests/conftest.py.


def delete_url(expense_id):
    return f"/expenses/{expense_id}/delete"


@pytest.fixture
def expense_id(user_id):
    return insert_expense(
        user_id,
        amount=12.5,
        category="Food",
        expense_date="2026-01-15",
        description="Original note",
    )


@pytest.fixture
def other_user_id(app):
    return create_user("Other", "other@example.com", "pw123456")


@pytest.fixture
def other_expense_id(other_user_id):
    return insert_expense(
        other_user_id,
        amount=77.0,
        category="Travel",
        description="Other user's secret",
    )


def _remove_user(user_id):
    conn = get_db()
    try:
        conn.execute("DELETE FROM expenses WHERE user_id = ?", (user_id,))
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
        conn.commit()
    finally:
        conn.close()


class TestAuthGuard:
    def test_get_logged_out_redirects_to_login(self, client, expense_id):
        response = client.get(delete_url(expense_id))
        assert response.status_code == 302
        assert "/login" in response.headers["Location"]
        assert fetch_row(expense_id) is not None

    def test_post_logged_out_redirects_and_keeps_expense(self, client, expense_id):
        response = client.post(delete_url(expense_id))
        assert response.status_code == 302
        assert "/login" in response.headers["Location"]
        assert fetch_row(expense_id) is not None


class TestStaleSession:
    def test_deleted_user_get_redirects_to_login(
        self, auth_client, expense_id, user_id
    ):
        _remove_user(user_id)
        response = auth_client.get(delete_url(expense_id))
        assert response.status_code == 302
        assert "/login" in response.headers["Location"]

    def test_deleted_user_post_redirects_to_login(self, auth_client, user_id):
        eid = insert_expense(user_id)
        _remove_user(user_id)
        response = auth_client.post(delete_url(eid))
        assert response.status_code == 302
        assert "/login" in response.headers["Location"]


class TestConfirmationPage:
    def test_get_own_expense_returns_200(self, auth_client, expense_id):
        assert auth_client.get(delete_url(expense_id)).status_code == 200

    def test_get_shows_amount_category_date_description(self, auth_client, expense_id):
        html = auth_client.get(delete_url(expense_id)).get_data(as_text=True)
        assert "₹" in html
        assert "12.50" in html
        assert "Food" in html
        assert "Original note" in html
        assert "2026" in html

    def test_get_empty_description_shows_dash(self, auth_client, user_id):
        eid = insert_expense(user_id, description="")
        html = auth_client.get(delete_url(eid)).get_data(as_text=True)
        assert "—" in html

    def test_get_null_description_shows_dash_not_none(self, auth_client, user_id):
        eid = insert_expense(user_id, description=None)
        html = auth_client.get(delete_url(eid)).get_data(as_text=True)
        assert "—" in html
        assert "None" not in html

    def test_get_has_delete_button_and_cancel_link(self, auth_client, expense_id):
        response = auth_client.get(delete_url(expense_id))
        assert b"Delete expense" in response.data
        assert b"Cancel" in response.data
        assert b'href="/profile"' in response.data

    def test_get_shows_heading_and_warning(self, auth_client, expense_id):
        response = auth_client.get(delete_url(expense_id))
        assert b"Delete expense" in response.data
        assert b"undone" in response.data

    def test_get_does_not_delete(self, auth_client, expense_id):
        before = fetch_row(expense_id)
        auth_client.get(delete_url(expense_id))
        auth_client.get(delete_url(expense_id))
        assert fetch_row(expense_id) == before

    def test_form_posts_to_delete_url_with_csrf_input(self, auth_client, expense_id):
        html = auth_client.get(delete_url(expense_id)).get_data(as_text=True)
        assert f'action="{delete_url(expense_id)}"' in html
        assert re.search(r'<form[^>]*method="POST"', html, re.IGNORECASE)
        assert 'name="csrf_token"' in html
        assert 'type="hidden"' in html


class TestPostDelete:
    def test_post_redirects_to_profile(self, auth_client, expense_id):
        response = auth_client.post(delete_url(expense_id))
        assert response.status_code == 302
        assert response.headers["Location"].endswith("/profile")

    def test_post_removes_row_from_db(self, auth_client, expense_id):
        auth_client.post(delete_url(expense_id))
        assert fetch_row(expense_id) is None

    def test_post_removes_row_from_recent_expenses(
        self, auth_client, user_id, expense_id
    ):
        auth_client.post(delete_url(expense_id))
        ids = [e["id"] for e in get_recent_expenses(user_id)]
        assert expense_id not in ids

    def test_post_removes_row_from_profile_page(self, auth_client, user_id):
        eid = insert_expense(user_id, description="Vanishing entry")
        keep = insert_expense(user_id, description="Staying entry")
        assert b"Vanishing entry" in auth_client.get("/profile").data
        auth_client.post(delete_url(eid))
        response = auth_client.get("/profile")
        assert b"Vanishing entry" not in response.data
        assert b"Staying entry" in response.data
        assert f"/expenses/{eid}/delete".encode() not in response.data
        assert f"/expenses/{keep}/delete".encode() in response.data

    def test_post_updates_totals_and_breakdown(self, auth_client, user_id):
        keep = insert_expense(user_id, amount=10.0, category="Food")
        gone = insert_expense(user_id, amount=30.0, category="Travel")
        before = get_expense_summary(user_id)
        assert before["total_spent"] == 40.0
        assert before["expense_count"] == 2
        auth_client.post(delete_url(gone))
        after = get_expense_summary(user_id)
        assert after["total_spent"] == 10.0
        assert after["expense_count"] == 1
        assert after["top_category"] == "Food"
        categories = [c["category"] for c in get_category_breakdown(user_id)]
        assert "Travel" not in categories
        assert "Food" in categories
        assert fetch_row(keep) is not None

    def test_post_deletes_only_that_row(
        self, auth_client, user_id, expense_id, other_expense_id
    ):
        sibling = insert_expense(user_id, description="Sibling")
        sibling_before = fetch_row(sibling)
        other_before = fetch_row(other_expense_id)
        auth_client.post(delete_url(expense_id))
        assert fetch_row(expense_id) is None
        assert fetch_row(sibling) == sibling_before
        assert fetch_row(other_expense_id) == other_before

    def test_second_post_returns_404(self, auth_client, expense_id):
        assert auth_client.post(delete_url(expense_id)).status_code == 302
        assert auth_client.post(delete_url(expense_id)).status_code == 404

    def test_get_after_delete_returns_404(self, auth_client, expense_id):
        auth_client.post(delete_url(expense_id))
        assert auth_client.get(delete_url(expense_id)).status_code == 404

    def test_helper_returning_zero_yields_404(
        self, auth_client, expense_id, monkeypatch
    ):
        monkeypatch.setattr(app_module, "delete_expense_by_id", lambda *a, **kw: 0)
        response = auth_client.post(delete_url(expense_id))
        assert response.status_code == 404

    def test_post_ignores_user_id_field(
        self, auth_client, user_id, expense_id, other_user_id, other_expense_id
    ):
        response = auth_client.post(
            delete_url(other_expense_id), data={"user_id": str(other_user_id)}
        )
        assert response.status_code == 404
        assert fetch_row(other_expense_id) is not None

    def test_post_user_id_field_does_not_affect_own_delete(
        self, auth_client, expense_id, other_user_id, other_expense_id
    ):
        response = auth_client.post(
            delete_url(expense_id), data={"user_id": str(other_user_id)}
        )
        assert response.status_code == 302
        assert fetch_row(expense_id) is None
        assert fetch_row(other_expense_id) is not None

    def test_other_http_methods_return_405(self, auth_client, expense_id):
        assert auth_client.put(delete_url(expense_id)).status_code == 405
        assert auth_client.delete(delete_url(expense_id)).status_code == 405
        assert fetch_row(expense_id) is not None


class TestOwnership:
    def test_get_other_users_expense_returns_404(self, auth_client, other_expense_id):
        response = auth_client.get(delete_url(other_expense_id))
        assert response.status_code == 404
        assert b"Other user's secret" not in response.data
        assert fetch_row(other_expense_id) is not None

    def test_post_other_users_expense_returns_404_and_keeps_row(
        self, auth_client, other_expense_id
    ):
        before = fetch_row(other_expense_id)
        response = auth_client.post(delete_url(other_expense_id))
        assert response.status_code == 404
        assert fetch_row(other_expense_id) == before


class TestMissingId:
    @pytest.mark.parametrize("method", ["get", "post"])
    def test_nonexistent_id_returns_404(self, auth_client, method):
        response = getattr(auth_client, method)(delete_url(999999))
        assert response.status_code == 404

    @pytest.mark.parametrize("method", ["get", "post"])
    def test_non_integer_id_returns_404(self, auth_client, method):
        response = getattr(auth_client, method)("/expenses/abc/delete")
        assert response.status_code == 404


class TestCsrf:
    @pytest.fixture
    def csrf_on(self, app, monkeypatch):
        monkeypatch.setitem(app.config, "CSRF_ENABLED", True)

    def _token(self, client, expense_id):
        client.get(delete_url(expense_id))
        with client.session_transaction() as sess:
            return sess["csrf_token"]

    def test_form_renders_session_token(self, auth_client, expense_id, csrf_on):
        token = self._token(auth_client, expense_id)
        response = auth_client.get(delete_url(expense_id))
        assert f'name="csrf_token" value="{token}"'.encode() in response.data

    def test_post_without_token_returns_400_and_keeps_row(
        self, auth_client, expense_id, csrf_on
    ):
        response = auth_client.post(delete_url(expense_id))
        assert response.status_code == 400
        assert fetch_row(expense_id) is not None

    def test_post_with_wrong_token_returns_400_and_keeps_row(
        self, auth_client, expense_id, csrf_on
    ):
        self._token(auth_client, expense_id)
        response = auth_client.post(delete_url(expense_id), data={"csrf_token": "nope"})
        assert response.status_code == 400
        assert fetch_row(expense_id) is not None

    def test_post_with_valid_token_deletes(self, auth_client, expense_id, csrf_on):
        token = self._token(auth_client, expense_id)
        response = auth_client.post(delete_url(expense_id), data={"csrf_token": token})
        assert response.status_code == 302
        assert fetch_row(expense_id) is None


class TestDeleteExpenseByIdHelper:
    def test_owned_row_returns_1_and_is_gone(self, user_id, expense_id):
        assert delete_expense_by_id(expense_id, user_id) == 1
        assert fetch_row(expense_id) is None

    def test_other_users_row_returns_0_and_survives(self, user_id, other_expense_id):
        assert delete_expense_by_id(other_expense_id, user_id) == 0
        assert fetch_row(other_expense_id) is not None

    def test_missing_id_returns_0(self, user_id):
        assert delete_expense_by_id(999999, user_id) == 0

    def test_only_target_row_removed(self, user_id, expense_id):
        sibling = insert_expense(user_id)
        delete_expense_by_id(expense_id, user_id)
        assert fetch_row(sibling) is not None


class TestProfileDeleteLink:
    def test_each_recent_expense_has_delete_link(self, auth_client, user_id):
        ids = [
            insert_expense(user_id, description="First"),
            insert_expense(user_id, description="Second"),
        ]
        response = auth_client.get("/profile")
        assert response.status_code == 200
        for eid in ids:
            assert f'href="/expenses/{eid}/delete"'.encode() in response.data, eid
            assert f'href="/expenses/{eid}/edit"'.encode() in response.data, eid

    def test_delete_link_has_aria_label_and_text(self, auth_client, user_id):
        eid = insert_expense(user_id, description="Lunch special")
        html = auth_client.get("/profile").get_data(as_text=True)
        match = re.search(
            rf'<a[^>]*href="/expenses/{eid}/delete"[^>]*>.*?</a>', html, re.DOTALL
        )
        assert match, "Delete link not found"
        tag = match.group(0)
        assert "aria-label=" in tag
        assert "Lunch special" in tag
        assert "Delete" in tag

    def test_delete_link_aria_label_falls_back_to_category(self, auth_client, user_id):
        eid = insert_expense(user_id, category="Health", description="")
        html = auth_client.get("/profile").get_data(as_text=True)
        match = re.search(
            rf'<a[^>]*href="/expenses/{eid}/delete"[^>]*>', html, re.DOTALL
        )
        assert match
        assert "Health" in match.group(0)

    def test_profile_does_not_link_other_users_delete(
        self, auth_client, expense_id, other_expense_id
    ):
        response = auth_client.get("/profile")
        assert f'href="/expenses/{expense_id}/delete"'.encode() in response.data
        assert f'href="/expenses/{other_expense_id}/delete"'.encode() not in (
            response.data
        )
