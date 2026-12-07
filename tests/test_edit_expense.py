import re
from datetime import date, timedelta

import pytest

import app as app_module
from conftest import default_expense_date, fetch_row, insert_expense
from database.db import CATEGORIES, create_user, get_db

# Fixtures (`user_id`, `auth_client`) and the insert_expense / fetch_row
# helpers live in tests/conftest.py.


def valid_form(**overrides):
    data = {
        "amount": "99.99",
        "category": "Bills",
        "date": date.today().isoformat(),
        "description": "Updated note",
    }
    data.update(overrides)
    return data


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
        assert f'value="{default_expense_date()}"'.encode() in response.data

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

    def test_post_returns_404_when_update_matches_no_row(
        self, auth_client, expense_id, monkeypatch
    ):
        # Simulates the expense being deleted between the ownership SELECT
        # and the UPDATE: the route must not report a successful save.
        monkeypatch.setattr(app_module, "update_expense", lambda *a, **kw: 0)
        response = auth_client.post(edit_url(expense_id), data=valid_form())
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


class TestNonFiniteAmounts:
    @pytest.mark.parametrize("value", ["nan", "NaN", "inf", "-inf", "Infinity"])
    def test_non_finite_amount_returns_400_and_row_unchanged(
        self, auth_client, expense_id, value
    ):
        before = fetch_row(expense_id)
        response = auth_client.post(
            edit_url(expense_id), data=valid_form(amount=value)
        )
        assert response.status_code == 400, value
        assert fetch_row(expense_id) == before


class TestOutputEscaping:
    EVIL = '"><script>alert(1)</script>'

    def test_edit_page_prefill_escapes_stored_description(self, auth_client, user_id):
        eid = insert_expense(user_id, description=self.EVIL)
        response = auth_client.get(edit_url(eid))
        assert response.status_code == 200
        assert b"<script>alert(1)</script>" not in response.data
        assert b"&lt;script&gt;" in response.data

    def test_profile_escapes_stored_description(self, auth_client, user_id):
        insert_expense(user_id, description=self.EVIL)
        response = auth_client.get("/profile")
        assert response.status_code == 200
        assert b"<script>alert(1)</script>" not in response.data
        assert b"&lt;script&gt;" in response.data

    def test_description_saved_via_edit_renders_escaped_on_profile(
        self, auth_client, expense_id
    ):
        auth_client.post(edit_url(expense_id), data=valid_form(description=self.EVIL))
        assert fetch_row(expense_id)["description"] == self.EVIL
        response = auth_client.get("/profile")
        assert b"<script>alert(1)</script>" not in response.data


class TestCategoryBreakdownAfterEdit:
    def _breakdown(self, client):
        body = client.get("/profile").get_data(as_text=True)
        return body[body.index("Spending by category") : body.index("Recent expenses")]

    def test_category_change_moves_amount_between_categories(
        self, auth_client, user_id
    ):
        eid = insert_expense(user_id, amount=100.0, category="Food")
        insert_expense(user_id, amount=50.0, category="Bills")
        before = self._breakdown(auth_client)
        assert "Food" in before and "Bills" in before
        auth_client.post(
            edit_url(eid), data=valid_form(amount="100.00", category="Shopping")
        )
        after = self._breakdown(auth_client)
        assert "Food" not in after, "old category should disappear"
        assert "Shopping" in after
        assert "Bills" in after

    def test_category_change_updates_ordering_highest_first(
        self, auth_client, user_id
    ):
        eid = insert_expense(user_id, amount=10.0, category="Food")
        insert_expense(user_id, amount=500.0, category="Bills")
        auth_client.post(
            edit_url(eid), data=valid_form(amount="900.00", category="Shopping")
        )
        after = self._breakdown(auth_client)
        assert after.index("Shopping") < after.index("Bills")

    def test_amount_change_updates_total_spent(self, auth_client, user_id):
        eid = insert_expense(user_id, amount=10.0)
        auth_client.post(edit_url(eid), data=valid_form(amount="1234.50"))
        body = auth_client.get("/profile").get_data(as_text=True)
        # Thousands separator format is not fixed by the spec.
        assert "₹1,234.50" in body or "₹1234.50" in body


class TestEditPageChrome:
    def test_title_is_edit_expense_brokeaf(self, auth_client, expense_id):
        html = auth_client.get(edit_url(expense_id)).get_data(as_text=True)
        assert "<title>Edit expense — BrokeAF</title>" in html or re.search(
            r"<title>\s*Edit expense — BrokeAF\s*</title>", html
        )

    def test_links_add_expense_css(self, auth_client, expense_id):
        response = auth_client.get(edit_url(expense_id))
        assert b"css/add_expense.css" in response.data

    def test_no_inline_style_block(self, auth_client, expense_id):
        response = auth_client.get(edit_url(expense_id))
        assert b"<style" not in response.data

    def test_cancel_links_to_profile(self, auth_client, expense_id):
        html = auth_client.get(edit_url(expense_id)).get_data(as_text=True)
        assert re.search(r'<a[^>]*href="/profile"[^>]*>\s*Cancel\s*</a>', html)

    def test_error_page_keeps_title_and_save_button(self, auth_client, expense_id):
        response = auth_client.post(edit_url(expense_id), data=valid_form(amount="x"))
        assert response.status_code == 400
        assert b"Edit expense" in response.data
        assert b"Save changes" in response.data
        assert f'action="{edit_url(expense_id)}"'.encode() in response.data

    def test_date_input_max_is_today(self, auth_client, expense_id):
        html = auth_client.get(edit_url(expense_id)).get_data(as_text=True)
        assert f'max="{date.today().isoformat()}"' in html


class TestProfileActionsColumn:
    def test_recent_expenses_table_has_actions_header(self, auth_client, expense_id):
        body = auth_client.get("/profile").get_data(as_text=True)
        section = body[body.index("Recent expenses") :]
        assert re.search(r"<th[^>]*>.*?Actions.*?</th>", section, re.S), section[:500]

    def test_edit_link_text_is_edit(self, auth_client, expense_id):
        html = auth_client.get("/profile").get_data(as_text=True)
        pattern = rf'<a[^>]*href="/expenses/{expense_id}/edit"[^>]*>\s*Edit\s*</a>'
        assert re.search(pattern, html)


class TestAddExpensePageStillWorks:
    def test_add_page_renders_heading_form_and_submit(self, auth_client):
        response = auth_client.get("/expenses/add")
        assert response.status_code == 200
        assert b"Add expense" in response.data
        assert b'action="/expenses/add"' in response.data
        assert b'name="amount"' in response.data
        assert b'name="category"' in response.data
        assert b'name="date"' in response.data
        assert b'name="description"' in response.data
        assert b"Save changes" not in response.data
        for category in CATEGORIES:
            assert category.encode() in response.data

    def test_add_page_links_css_and_cancel(self, auth_client):
        response = auth_client.get("/expenses/add")
        assert b"css/add_expense.css" in response.data
        assert b'href="/profile"' in response.data

    def test_add_valid_post_still_creates_row_and_redirects(self, auth_client, user_id):
        response = auth_client.post("/expenses/add", data=valid_form())
        assert response.status_code == 302
        assert response.headers["Location"].endswith("/profile")
        conn = get_db()
        try:
            count = conn.execute(
                "SELECT COUNT(*) FROM expenses WHERE user_id = ?", (user_id,)
            ).fetchone()[0]
        finally:
            conn.close()
        assert count == 1

    def test_add_invalid_post_returns_400_and_refills(self, auth_client):
        response = auth_client.post(
            "/expenses/add", data=valid_form(amount="abc", description="keepme")
        )
        assert response.status_code == 400
        assert b"Enter a valid amount" in response.data
        assert b"keepme" in response.data


class TestStaleSession:
    def test_deleted_user_get_redirects_to_login(self, auth_client, expense_id, user_id):
        conn = get_db()
        try:
            conn.execute("DELETE FROM expenses WHERE user_id = ?", (user_id,))
            conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
            conn.commit()
        finally:
            conn.close()
        response = auth_client.get(edit_url(expense_id))
        assert response.status_code == 302
        assert "/login" in response.headers["Location"]

    def test_deleted_user_post_redirects_to_login(self, auth_client, user_id):
        eid = insert_expense(user_id)
        conn = get_db()
        try:
            conn.execute("DELETE FROM expenses WHERE user_id = ?", (user_id,))
            conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
            conn.commit()
        finally:
            conn.close()
        response = auth_client.post(edit_url(eid), data=valid_form())
        assert response.status_code == 302
        assert "/login" in response.headers["Location"]


class TestExpenseCountSideEffects:
    def _count(self):
        conn = get_db()
        try:
            return conn.execute("SELECT COUNT(*) FROM expenses").fetchone()[0]
        finally:
            conn.close()

    def test_count_unchanged_after_valid_edit(self, auth_client, user_id, expense_id):
        insert_expense(user_id)
        before = self._count()
        auth_client.post(edit_url(expense_id), data=valid_form())
        assert self._count() == before

    def test_count_unchanged_after_invalid_edit(self, auth_client, user_id, expense_id):
        insert_expense(user_id)
        before = self._count()
        auth_client.post(edit_url(expense_id), data=valid_form(amount="-1"))
        assert self._count() == before

    def test_count_unchanged_after_cross_user_attempt(
        self, auth_client, other_expense_id
    ):
        before = self._count()
        auth_client.post(edit_url(other_expense_id), data=valid_form())
        assert self._count() == before

    def test_repeated_edits_last_write_wins(self, auth_client, expense_id):
        auth_client.post(edit_url(expense_id), data=valid_form(amount="1.00"))
        auth_client.post(edit_url(expense_id), data=valid_form(amount="2.00"))
        assert fetch_row(expense_id)["amount"] == 2.0
        assert self._count() == 1
