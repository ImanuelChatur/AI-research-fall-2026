import sqlite3
import time

from flask import (
    Blueprint, flash, g, redirect, render_template, request, session, url_for
)
from werkzeug.security import check_password_hash, generate_password_hash

from .db import get_db
from .security import check_csrf, is_safe_next

bp = Blueprint("auth", __name__)


@bp.before_app_request
def load_logged_in_user():
    user_id = session.get("user_id")
    if user_id is None:
        g.user = None
    else:
        g.user = get_db().execute(
            "SELECT id, username, display_name, role FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()


@bp.route("/register", methods=("GET", "POST"))
def register():
    if request.method == "POST":
        check_csrf()
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "")
        error = None

        if not username or not email or not password:
            error = "All fields are required."
        elif len(password) < 8:
            error = "Password must be at least 8 characters."

        if error is None:
            db = get_db()
            try:
                db.execute(
                    "INSERT INTO users (username, email, password_hash, created_at)"
                    " VALUES (?, ?, ?, ?)",
                    (username, email, generate_password_hash(password),
                     int(time.time())),
                )
                db.commit()
            except sqlite3.IntegrityError:
                error = "Username or email is already taken."
            else:
                flash("Account created. Please log in.")
                return redirect(url_for("auth.login"))

        flash(error)

    return render_template("auth/register.html")


@bp.route("/login", methods=("GET", "POST"))
def login():
    next_url = request.values.get("next", "")

    if request.method == "POST":
        check_csrf()
        username = request.form.get("username", "")
        password = request.form.get("password", "")
        user = get_db().execute(
            "SELECT id, password_hash FROM users WHERE username = ?",
            (username,),
        ).fetchone()

        if user is not None and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            if is_safe_next(next_url):
                return redirect(next_url)
            return redirect(url_for("index"))

        flash("Invalid username or password.")

    return render_template("auth/login.html", next_url=next_url)


@bp.route("/logout", methods=("POST",))
def logout():
    check_csrf()
    session.clear()
    return redirect(url_for("index"))