# Spec: Delete Expense

## Overview
Step 9 replaces the `/expenses/<id>/delete` stub. A logged-in user will be able
to permanently delete one of their own expenses. Step 8 added a way to fix a
wrong expense, but there is still no way to remove a duplicate or an entry
added by mistake.

Deleting is irreversible, so it works in two parts:
- **GET** shows a confirmation page summarising the expense.
- **POST** from that page performs the delete. The POST is protected by the
  existing CSRF hook.

GET never changes data, so a link click, browser prefetch or crawler cannot
delete anything.

Each row in the profile page's Recent expenses table gets a "Delete" link next
to "Edit". The ownership rules are the same as Step 8: a user must never be
able to see or delete another user's expense. This is the last stub route in
the roadmap.

## Depends on
- **Step 1: Database setup.** The `expenses` table and `get_db()` with
  `PRAGMA foreign_keys = ON`. No other table references `expenses`, so a hard
  delete is safe.
- **Step 3: Login / Logout.** `session["user_id"]` and `get_current_user()`.
- **Step 5: Backend connection.** The profile Recent expenses table;
  `get_recent_expenses` returns each row's `id`.
- **Step 7: Add expense.** `add_expense.css` and its `.expense-actions`
  layout.
- **Step 8: Edit expense.**
  - `get_expense_by_id(expense_id, user_id)`.
  - The `<int:expense_id>` URL convention.
  - The profile actions column (`td.expense-actions-col`) and
    `.expense-edit-link`.

## Routes
- `GET /expenses/<int:expense_id>/delete` renders a confirmation page showing
  the expense's details. Logged-in, owner only.
- `POST /expenses/<int:expense_id>/delete` deletes the expense and redirects to
  `/profile`. Logged-in, owner only.

Both methods share one endpoint, `delete_expense`, declared with
`methods=["GET", "POST"]`.
- Rename the stub's URL parameter from `id` to `expense_id` to match
  `edit_expense`.
- Keep the `<int:...>` converter so non-integer IDs 404 automatically.
- Other HTTP methods get 405 automatically.

### Access rules
1. Start with `user = get_current_user()`. If it returns `None`, redirect to
   `url_for('login')`.
2. For both GET and POST, load the expense with
   `get_expense_by_id(expense_id, user["id"])`.
   - If it returns `None`, call `abort(404)`. This covers both a missing ID and
     an ID owned by another user.
   - Use 404 rather than 403 in both cases, so the route does not reveal which
     expense IDs exist.
3. On POST, call `delete_expense_by_id(expense_id, user["id"])`.
   - If it returns `0` (the row disappeared between the SELECT and the
     DELETE), call `abort(404)`.
   - Otherwise, `redirect(url_for("profile"))`.
4. `user_id` always comes from the session, and the expense ID only from the
   URL. Ignore every POST field except `csrf_token`.
5. Show no flash message (the app has no flash support). The row simply
   disappears from the profile page.

## Database changes
No schema changes. The `expenses` table stays as it is.

Add one helper to `database/db.py`, placed after `update_expense`. Use the same
connection pattern: open with `get_db()` and close in `finally`.
- `delete_expense_by_id(expense_id, user_id)`
  - Runs `DELETE FROM expenses WHERE id = ? AND user_id = ?` and commits.
  - Returns `cursor.rowcount`: 1 when the row was deleted, 0 when no owned row
    matched.

The helper is named `delete_expense_by_id` so it doesn't clash with the view
function `delete_expense`. It also pairs with `get_expense_by_id`. Import it
without an alias, because tests monkeypatch helpers on the `app` module by name.

The DELETE filters on `user_id` in its `WHERE` clause, so ownership is enforced
in SQL as well as in the route.

## Templates
- **Create:** `templates/delete_expense.html`
  - Extends `base.html`, with the title "Delete expense — BrokeAF".
  - In `{% block head %}`, link `css/add_expense.css` (reused for the
    `.expense-actions` layout) and `css/delete_expense.css`.
  - Same layout as `edit_expense.html`:
    `section.auth-section > div.auth-container > div.auth-header` with
    `h1.auth-title` "Delete expense" and `p.auth-subtitle` "This can't be
    undone", followed by a `div.auth-card`.
  - Inside the card, a `<dl class="expense-summary">` lists:
    - the amount, formatted with `|inr`
    - the category
    - the date, formatted with `|datefmt`
    - the description, or "—" when it is empty
  - Below the summary, the form:
    `<form method="POST" action="{{ url_for('delete_expense', expense_id=expense_id) }}">`.
    It contains:
    - the hidden `csrf_token` input
    - a `div.expense-actions` holding
      `<button type="submit" class="btn-submit btn-danger">Delete expense</button>`
      and `<a href="{{ url_for('profile') }}" class="btn-ghost">Cancel</a>`
  - The view passes `expense=expense, expense_id=expense_id`. Do not include
    `_expense_form.html`; this page is not an edit form.
- **Modify:** `templates/profile.html`
  - In each row's `td.expense-actions-col`, add a Delete link after the Edit
    link:
    `<a href="{{ url_for('delete_expense', expense_id=e['id']) }}" class="expense-delete-link" aria-label="Delete {{ e['description'] or e['category'] }} on {{ e['date']|datefmt }}">Delete</a>`
  - Leave the Edit link's markup unchanged.

## Files to change
- `app.py`
  - Import `delete_expense_by_id` from `database.db`.
  - Replace the `delete_expense` stub with the GET/POST implementation
    described above.
  - Move the view to directly after `edit_expense`.
  - Remove the "Placeholder routes" section header, which will then be empty.
- `database/db.py`: add `delete_expense_by_id()`.
- `templates/profile.html`: add the Delete link to each row.
- `static/css/profile.css`
  - Add `.expense-delete-link`. Match `.expense-edit-link`'s size, weight,
    hover underline and `:focus-visible` outline, but use `var(--danger)` for
    the colour and the outline.
  - Space the two links apart, e.g.
    `.expense-actions-col a + a { margin-left: 0.75rem; }`.
- `tests/test_add_expense.py`: remove
  `TestStubsUntouched::test_delete_stub_still_placeholder`, and the class too if
  it ends up empty.
- `tests/test_edit_expense.py`: remove
  `TestStubsUntouched::test_delete_stub_still_placeholder` and
  `TestProfileEditLink::test_profile_has_no_delete_link`. Both assert the
  pre-Step-9 behaviour.
- `CLAUDE.md`
  - In the routes table, change the row to
    `GET/POST /expenses/<id>/delete` and mark it Implemented. Describe the
    confirmation page, the owner-only access, the 404 for missing or not-owned
    IDs, and that POST deletes via `delete_expense_by_id` and redirects to
    `/profile`.
  - Add `delete_expense_by_id` to the "Reuse existing DB helpers" list.
  - Add `delete_expense.css` to the architecture tree.
  - No stubs remain, so reword the "Do not implement a stub route…" note to
    say so.

## Files to create
- `templates/delete_expense.html`
- `static/css/delete_expense.css`
  - `.expense-summary`: a two-column grid for the `<dt>`/`<dd>` pairs.
  - `.expense-actions .btn-danger`: `background: var(--danger)`. For the hover
    state use another variable (e.g. `var(--ink)`) or `opacity`, not a
    hardcoded darker hex.
  - A `:focus-visible` outline in `var(--danger)`.
- `tests/test_delete_expense.py`, written by the spec-test-writer subagent
  after implementation.

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs.
- Parameterised queries only (`?` placeholders, never f-strings in SQL).
- Passwords hashed with werkzeug (this step does not handle passwords).
- Use CSS variables. Never hardcode hex values.
- All templates extend `base.html`.
- DB logic lives only in `database/db.py`. The route calls
  `get_expense_by_id()` and `delete_expense_by_id()`.
- The DELETE filters on **both** `id` and `user_id`.
- GET has no side effects. Only POST deletes.
- A missing or not-owned expense gets `abort(404)`, never a raw string return.
- The confirmation form includes the hidden `csrf_token` input.
- Use `url_for()` for every internal link and form action.
- No inline `<style>`. Page-specific styles go in `delete_expense.css`.
- No JavaScript, including `confirm()` dialogs. The confirmation page is the
  safeguard.

## Definition of done
- [ ] GET or POST to `/expenses/<id>/delete` while logged out redirects to
      `/login`, and the expense still exists.
- [ ] A stale session (the user row has been deleted) redirects to `/login` on
      both GET and POST.
- [ ] GET for your own expense returns 200. The page shows the amount
      (₹-formatted), category, date and description ("—" if empty), a
      "Delete expense" button, and a Cancel link to `/profile`.
- [ ] After a GET, the expense still exists in the DB.
- [ ] The confirmation form posts to `/expenses/<id>/delete` and contains a
      hidden `csrf_token` input.
- [ ] POST for your own expense returns 302 to `/profile`. Afterwards:
  - [ ] the row is gone from the DB
  - [ ] the row is gone from Recent expenses
  - [ ] the totals and category breakdown reflect the removal
- [ ] POST deletes only that row. Your other expenses and other users'
      expenses are untouched.
- [ ] GET or POST for another user's expense returns 404, and that expense
      still exists.
- [ ] GET or POST for a non-existent ID (e.g. `/expenses/999999/delete`)
      returns 404.
- [ ] A second POST to an already-deleted ID returns 404.
- [ ] If `delete_expense_by_id` returns 0 (simulated with monkeypatch), POST
      returns 404.
- [ ] A `user_id` field added to the POST body is ignored.
- [ ] With CSRF enabled, a POST without a valid token is rejected with 400 and
      the expense still exists.
- [ ] `delete_expense_by_id` returns:
  - [ ] 1 for an owned row, which is then gone
  - [ ] 0 for a row owned by someone else, which survives
  - [ ] 0 for a missing ID
- [ ] Each row in Recent expenses on `/profile` has a "Delete" link (with an
      aria-label) to that expense's delete page, next to "Edit".
- [ ] The obsolete stub and no-delete-link tests are removed, and the full
      test suite passes (`pytest`).
