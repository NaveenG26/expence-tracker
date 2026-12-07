import calendar
import hmac
import math
import os
import secrets
import sqlite3
from datetime import date, datetime

from flask import (
    Flask,
    abort,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash

from database.db import (
    CATEGORIES,
    create_expense,
    create_user,
    delete_expense_by_id,
    get_category_breakdown,
    get_expense_by_id,
    get_expense_summary,
    get_recent_expenses,
    get_user_by_email,
    get_user_by_id,
    init_db,
    seed_db,
    seed_dummy_expenses,
    update_expense,
)

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-only-insecure-key")
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["CSRF_ENABLED"] = True
# New accounts get ~50 demo expenses unless SEED_DUMMY_EXPENSES is "false"
app.config["SEED_DUMMY_EXPENSES"] = (
    os.environ.get("SEED_DUMMY_EXPENSES", "true").lower() != "false"
)


# ------------------------------------------------------------------ #
# Auth and CSRF helpers                                               #
# ------------------------------------------------------------------ #


def get_current_user():
    """Return the logged-in user row, or None (clearing a stale session)."""
    user_id = session.get("user_id")
    if not user_id:
        return None
    user = get_user_by_id(user_id)
    if user is None:
        session.clear()
    return user


def get_csrf_token():
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
    return token


app.jinja_env.globals["csrf_token"] = get_csrf_token


@app.before_request
def check_csrf_token():
    if request.method != "POST" or not app.config["CSRF_ENABLED"]:
        return
    expected = session.get("csrf_token")
    submitted = request.form.get("csrf_token", "")
    if not expected or not hmac.compare_digest(expected, submitted):
        abort(400)


# ------------------------------------------------------------------ #
# Template filters                                                    #
# ------------------------------------------------------------------ #


@app.template_filter("inr")
def format_inr(value):
    return f"₹{(value or 0):.2f}"


@app.template_filter("datefmt")
def format_date(value, fmt="%d %b %Y"):
    try:
        return datetime.strptime(str(value)[:10], "%Y-%m-%d").strftime(fmt)
    except (TypeError, ValueError):
        return value


# ------------------------------------------------------------------ #
# Date filter helpers                                                 #
# ------------------------------------------------------------------ #

FILTER_ERROR_REVERSED = "Start date must be before end date."


def _parse_iso_date(value):
    try:
        return datetime.strptime((value or "").strip(), "%Y-%m-%d").date()
    except ValueError:
        return None


def parse_date_range(args):
    """Return (date_from, date_to, filter_error) from query args.

    Dates come back as normalised ISO strings, or None when the filter
    should not apply (either bound missing, malformed, or reversed).
    """
    start = _parse_iso_date(args.get("date_from"))
    end = _parse_iso_date(args.get("date_to"))
    if start is None or end is None:
        return None, None, None
    if start > end:
        return None, None, FILTER_ERROR_REVERSED
    return start.isoformat(), end.isoformat(), None


def months_ago(d, months):
    """Same day `months` calendar months earlier, clamped to month end."""
    year, month = divmod(d.year * 12 + (d.month - 1) - months, 12)
    month += 1
    day = min(d.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def build_presets(today, date_from=None, date_to=None):
    end = today.isoformat()
    ranges = [
        ("This Month", today.replace(day=1).isoformat(), end),
        ("Last 3 Months", months_ago(today, 3).isoformat(), end),
        ("Last 6 Months", months_ago(today, 6).isoformat(), end),
        ("All Time", None, None),
    ]
    return [
        {
            "label": label,
            "date_from": start,
            "date_to": stop,
            "active": (start, stop) == (date_from, date_to),
        }
        for label, start, stop in ranges
    ]


# ------------------------------------------------------------------ #
# Expense form helpers                                                #
# ------------------------------------------------------------------ #

MAX_AMOUNT = 10_000_000
MAX_DESCRIPTION_LENGTH = 200


def expense_form_context(today):
    """Template context shared by the add and edit expense forms."""
    return {
        "categories": CATEGORIES,
        "today": today.isoformat(),
        "max_amount": MAX_AMOUNT,
        "max_description_length": MAX_DESCRIPTION_LENGTH,
    }


def validate_expense_form(form, today):
    """Return (values, error) for an add/edit expense form.

    On success `values` matches create_expense()'s keyword arguments and
    `error` is None. On failure `values` is None. Never reads user_id.
    """
    try:
        amount = float((form.get("amount") or "").strip())
    except ValueError:
        return None, "Enter a valid amount"
    if not math.isfinite(amount):
        return None, "Enter a valid amount"
    amount = round(amount, 2)
    if amount <= 0:
        return None, "Amount must be greater than zero"
    if amount > MAX_AMOUNT:
        return None, f"Amount must be {MAX_AMOUNT:,} or less"

    category = (form.get("category") or "").strip()
    if category not in CATEGORIES:
        return None, "Choose a valid category"

    expense_date = _parse_iso_date(form.get("date"))
    if expense_date is None:
        return None, "Enter a valid date"
    if expense_date > today:
        return None, "Date cannot be in the future"

    description = (form.get("description") or "").strip() or None
    if description and len(description) > MAX_DESCRIPTION_LENGTH:
        return (
            None,
            f"Description must be {MAX_DESCRIPTION_LENGTH} characters or fewer",
        )

    return {
        "amount": amount,
        "category": category,
        "expense_date": expense_date.isoformat(),
        "description": description,
    }, None


# ------------------------------------------------------------------ #
# Routes                                                              #
# ------------------------------------------------------------------ #


@app.route("/")
def landing():
    return render_template("landing.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "GET":
        return render_template("register.html")

    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    error = None
    if not name:
        error = "Name is required"
    elif not email or "@" not in email:
        error = "Enter a valid email address"
    elif len(password) < 8:
        error = "Password must be at least 8 characters"

    if not error:
        try:
            user_id = create_user(name, email, password)
        except sqlite3.IntegrityError:
            error = "An account with that email already exists"
        else:
            if app.config["SEED_DUMMY_EXPENSES"]:
                seed_dummy_expenses(user_id)

    if error:
        return (
            render_template("register.html", error=error, name=name, email=email),
            400,
        )
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id"):
        return redirect(url_for("profile"))

    if request.method == "GET":
        return render_template("login.html")

    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    user = get_user_by_email(email) if email and password else None
    if user is None or not check_password_hash(user["password_hash"], password):
        return (
            render_template(
                "login.html", error="Invalid email or password", email=email
            ),
            400,
        )

    session.clear()
    session["user_id"] = user["id"]
    session["user_name"] = user["name"]
    return redirect(url_for("profile"))


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("landing"))


@app.route("/profile")
def profile():
    user = get_current_user()
    if user is None:
        return redirect(url_for("login"))
    user_id = user["id"]

    date_from, date_to, filter_error = parse_date_range(request.args)
    date_range = {"date_from": date_from, "date_to": date_to}
    return render_template(
        "profile.html",
        user=user,
        summary=get_expense_summary(user_id, **date_range),
        category_breakdown=get_category_breakdown(user_id, **date_range),
        recent_expenses=get_recent_expenses(user_id, **date_range),
        presets=build_presets(date.today(), date_from, date_to),
        date_from=date_from,
        date_to=date_to,
        filter_error=filter_error,
        is_filtered=date_from is not None,
    )


@app.route("/expenses/add", methods=["GET", "POST"])
def add_expense():
    user = get_current_user()
    if user is None:
        return redirect(url_for("login"))

    today = date.today()
    form = {"date": today.isoformat()}
    error = None

    if request.method == "POST":
        values, error = validate_expense_form(request.form, today)
        if not error:
            create_expense(user["id"], **values)
            return redirect(url_for("profile"))
        form = request.form

    status = 400 if error else 200
    page = render_template(
        "add_expense.html", form=form, error=error, **expense_form_context(today)
    )
    return page, status


@app.route("/expenses/<int:expense_id>/edit", methods=["GET", "POST"])
def edit_expense(expense_id):
    user = get_current_user()
    if user is None:
        return redirect(url_for("login"))

    # Missing and not-owned both 404, so expense IDs can't be probed.
    expense = get_expense_by_id(expense_id, user["id"])
    if expense is None:
        abort(404)

    today = date.today()
    form = {
        "amount": f"{expense['amount']:.2f}",
        "category": expense["category"],
        "date": expense["date"],
        "description": expense["description"] or "",
    }
    error = None

    if request.method == "POST":
        values, error = validate_expense_form(request.form, today)
        if not error:
            if update_expense(expense_id, user["id"], **values) == 0:
                abort(404)  # deleted between the SELECT and the UPDATE
            return redirect(url_for("profile"))
        form = request.form

    status = 400 if error else 200
    page = render_template(
        "edit_expense.html",
        form=form,
        error=error,
        expense_id=expense_id,
        **expense_form_context(today),
    )
    return page, status


@app.route("/expenses/<int:expense_id>/delete", methods=["GET", "POST"])
def delete_expense(expense_id):
    user = get_current_user()
    if user is None:
        return redirect(url_for("login"))

    # Missing and not-owned both 404, so expense IDs can't be probed.
    expense = get_expense_by_id(expense_id, user["id"])
    if expense is None:
        abort(404)

    if request.method == "POST":
        if delete_expense_by_id(expense_id, user["id"]) == 0:
            abort(404)  # deleted between the SELECT and the DELETE
        return redirect(url_for("profile"))

    return render_template(
        "delete_expense.html", expense=expense, expense_id=expense_id
    )


if __name__ == "__main__":
    with app.app_context():
        init_db()
        seed_db()
    app.run(debug=True, port=5001)
