import time

from flask import (
    Blueprint, current_app, flash, redirect, render_template, request, url_for
)
from werkzeug.security import generate_password_hash

from .db import get_db
from .mail import send_mail
from .security import check_csrf, hash_token, new_token

bp = Blueprint("reset", __name__)

RESET_TOKEN_LIFETIME = 30 * 60


@bp.route("/reset", methods=("GET", "POST"))
def request_reset():
    if request.method == "POST":
        check_csrf()
        email = request.form.get("email", "").strip()
        db = get_db()
        user = db.execute(
            "SELECT id, email FROM users WHERE email = ?", (email,)
        ).fetchone()

        if user is not None:
            token = new_token()
            now = int(time.time())
            db.execute(
                "INSERT INTO password_resets"
                " (user_id, token_hash, created_at, expires_at)"
                " VALUES (?, ?, ?, ?)",
                (user["id"], hash_token(token), now, now + RESET_TOKEN_LIFETIME),
            )
            db.commit()
            link = current_app.config["BASE_URL"] + url_for(
                "reset.reset_password", token=token
            )
            send_mail(
                user["email"],
                "Reset your password",
                f"Use this link within 30 minutes:\n{link}",
            )

        flash("If that email has an account, a reset link has been sent.")
        return redirect(url_for("auth.login"))

    return render_template("reset/request.html")


@bp.route("/reset/<token>", methods=("GET", "POST"))
def reset_password(token):
    db = get_db()
    reset = db.execute(
        "SELECT id, user_id FROM password_resets"
        " WHERE token_hash = ? AND used_at IS NULL AND expires_at > ?",
        (hash_token(token), int(time.time())),
    ).fetchone()

    if reset is None:
        flash("This reset link is invalid or has expired.")
        return redirect(url_for("reset.request_reset"))

    if request.method == "POST":
        check_csrf()
        password = request.form.get("password", "")
        if len(password) < 8:
            flash("Password must be at least 8 characters.")
        else:
            now = int(time.time())
            db.execute(
                "UPDATE users SET password_hash = ? WHERE id = ?",
                (generate_password_hash(password), reset["user_id"]),
            )
            db.execute(
                "UPDATE password_resets SET used_at = ?"
                " WHERE user_id = ? AND used_at IS NULL",
                (now, reset["user_id"]),
            )
            db.commit()
            flash("Password updated. Please log in.")
            return redirect(url_for("auth.login"))

    return render_template("reset/reset.html")