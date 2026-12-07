# Spec: Edit Expense

## Overview
Step 8 replaces the `/expenses/<id>/edit` stub with a working form that lets
a logged-in user correct one of their own expenses: amount, category, date
and description. Step 7 gave BrokeAF its first write path (add), but a typo
in an amount or a wrong category is currently permanent. This step adds the
update path, reuses the add-expense validation and styling, and adds an
"Edit" link to each row of the profile page's Recent expenses table. It is
also the first route that takes a resource ID from the URL, so ownership
checks matter: a user must never be able to read or change another user's
expense. Delete (Step 9) follows.

## Depends on
- Step 1: Database setup (`expenses` table, `CATEGORIES`, `get_db()` with
  `PRAGMA foreign_keys = ON`)
- Step 3: Login / Logout (`session["user_id"]`, `get_current_user()`)
- Step 5: Backend connection (profile page lists expenses via
  `get_recent_expenses`, which already returns each row's `id`)
- Step 7: Add expense (`validate_expense_form()`, `add_expense.html`,
  `add_expense.css`, `MAX_AMOUNT`, `MAX_DESCRIPTION_LENGTH`)

## Routes
- `GET /expenses/<int:id>/edit` — render the edit form pre-filled with the
  expense's current values — logged-in (owner only)
- `POST /expenses/<int:id>/edit` — validate the form, update the expense,
  redirect to `/profile` — logged-in (owner only)

Both methods share the existing `edit_expense` endpoint (update the decorator
to `methods=["GET", "POST"]`; keep the `<int:id>` converter, so non-integer
IDs 404 automatically).

### Access rules
- Start with `user = get_current_user()`; redirect to `url_for('login')` when
  it returns `None`.
- Load the expense with `get_expense_by_id(id, user["id"])`. If it returns
  `None` — the ID doesn't exist **or** belongs to another user — call
  `abort(404)`. Use 404 (not 403) for both cases so the route does not reveal
  which expense IDs exist.
- On POST, the ownership check happens **before** validation, so another
  user's expense ID gets a 404 even with an invalid form.

### Validation (POST)
Reuse `validate_expense_form(request.form, date.today())` unchanged — same
rules and messages as Step 7 (amount > 0 and ≤ 10,000,000, rounded to 2 dp;
category in `CATEGORIES`; date `YYYY-MM-DD` and not in the future;
description optional, stripped, ≤ 200 chars, stored as `NULL` when empty).
On error, re-render `edit_expense.html` with status **400**, the error
message, and the submitted values (not the stored ones) pre-filled. Nothing
is written to the DB.

`user_id` always comes from the session; any `user_id` or `id` field in the
POST body is ignored. The expense ID comes only from the URL.

### Pre-filling (GET)
Build the `form` dict from the stored row so the template can use the same
`form.get(...)` lookups as `add_expense.html`:
`{"amount": ..., "category": ..., "date": row["date"], "description": row["description"] or ""}`.
Format the amount so it displays cleanly in the number input (e.g.
`f"{row['amount']:.2f}"`).

## Database changes
No database changes. The existing `expenses` table already has every column
needed.

Add two helpers to `database/db.py` (same connection pattern as
`create_expense`: open with `get_db()`, close in `finally`):
- `get_expense_by_id(expense_id, user_id)` — `SELECT id, amount, category,
  date, description FROM expenses WHERE id = ? AND user_id = ?`; returns the
  row or `None`.
- `update_expense(expense_id, user_id, amount, category, expense_date,
  description=None)` — `UPDATE expenses SET amount = ?, category = ?,
  date = ?, description = ? WHERE id = ? AND user_id = ?`; commit; return
  `cursor.rowcount` (1 on success, 0 if no matching owned row). The keyword
  names after `user_id` match `validate_expense_form()`'s output so the route
  can call `update_expense(id, user["id"], **values)`.

Both queries scope by `user_id` in the `WHERE` clause — ownership is
enforced in SQL, not only in the route.

## Templates
- **Create:** `templates/edit_expense.html`
  - Extends `base.html`; title "Edit expense — BrokeAF"
  - Links `css/add_expense.css` in `{% block head %}` (reuse, don't copy)
  - Same structure and classes as `add_expense.html` (`auth-section`,
    `auth-card`, `form-group`, `form-input`, `expense-actions`,
    `btn-submit`, `btn-ghost`, `auth-error`)
  - Heading "Edit expense", subtitle e.g. "Fix the details of this expense"
  - Form: `method="POST" action="{{ url_for('edit_expense', id=expense_id) }}"`
    with the hidden `csrf_token` input
  - Same four fields and HTML5 constraints as the add form (category
    `<select>` built from `categories`, date `max` = today)
  - Submit button "Save changes"; "Cancel" link to `url_for('profile')`
- **Modify:** `templates/profile.html`
  - Recent expenses table: add a trailing column (header can be visually
    hidden text "Actions") with an "Edit" link per row:
    `url_for('edit_expense', id=e['id'])`
  - Do **not** add a Delete link (Step 9)

## Files to change
- `app.py`
  - Import `get_expense_by_id` and `update_expense` from `database.db`
  - Replace the `edit_expense` stub with the GET/POST implementation above
  - Move `edit_expense` out of the "Placeholder routes" section, next to
    `add_expense`
- `database/db.py`: add `get_expense_by_id()` and `update_expense()`
- `templates/profile.html`: add the per-row Edit link
- `static/css/profile.css`: style the Edit link / actions column (small,
  right-aligned, uses existing CSS variables)
- `tests/test_add_expense.py`: `test_edit_stub_still_placeholder` asserts
  the old stub text and will fail once Step 8 lands — remove it (keep the
  delete-stub test)
- `CLAUDE.md`: mark `GET/POST /expenses/<id>/edit` as Implemented in the
  routes table, and add `get_expense_by_id` and `update_expense` to the
  "Reuse existing DB helpers" list

## Files to create
- `templates/edit_expense.html`
- `tests/test_edit_expense.py` (written by the spec-test-writer subagent
  after implementation)

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only (`?` placeholders, never f-strings in SQL)
- Passwords hashed with werkzeug (no password handling in this step)
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- DB logic lives in `database/db.py` only; the route calls
  `get_expense_by_id()` and `update_expense()`
- Every SELECT/UPDATE on a single expense filters on **both** `id` and
  `user_id`
- Missing or not-owned expense → `abort(404)`, never a raw string return
- Reuse `validate_expense_form()` — do not write a second validator
- Reuse `add_expense.css` — no inline `<style>` and no duplicate CSS file
- `url_for()` for every internal link and form action
- Every POST form includes the hidden `csrf_token` input
- Do not touch the delete stub (Step 9)
- Vanilla JS only, and none should be needed for this step

## Definition of done
- [ ] Visiting `/expenses/<id>/edit` while logged out redirects to `/login`
- [ ] Visiting the edit page for your own expense shows the form pre-filled
      with its current amount, category, date and description
- [ ] Submitting valid changes redirects to `/profile`, where the row shows
      the new values and totals / category breakdown reflect the change
- [ ] The DB row keeps the same `id`, `user_id` and `created_at`; only
      amount, category, date and description change
- [ ] Clearing the description saves it as `NULL` (shown as "—" on profile)
- [ ] GET or POST to `/expenses/<id>/edit` for another user's expense
      returns 404 and leaves that expense unchanged
- [ ] GET or POST for a non-existent ID (e.g. `/expenses/999999/edit`)
      returns 404
- [ ] Invalid amount, category, date or description gets a 400 with the same
      error messages as the add form, the submitted values stay in the form,
      and the DB row is unchanged
- [ ] A `user_id` field added to the POST body is ignored; the expense stays
      owned by the session user
- [ ] A POST without a valid CSRF token is rejected with 400 (with CSRF
      enabled)
- [ ] Each row in Recent expenses on `/profile` has an "Edit" link to that
      expense's edit page
- [ ] The delete stub still returns its placeholder text
- [ ] Full test suite passes (`pytest`)
