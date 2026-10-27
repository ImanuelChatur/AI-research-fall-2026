import sqlite3
import time
from flask import (Blueprint, request, flash, redirect,
                   url_for, render_template, g, abort, make_response)
from .security import check_csrf, hash_token, new_token

from blog.db import get_db
from blog.decorators import login_required
from blog.security import check_csrf

bp = Blueprint('account', __name__)

@bp.route("/account", methods=("GET", "POST"))
@login_required
def profile():
    db = get_db()

    if request.method == "POST":
        check_csrf()
        display_name = request.form.get("display_name", "").strip()
        bio = request.form.get("bio", "").strip()
        email = request.form.get("email", "").strip()

        if not email:
            flash("Email is required.")
        else:
            try:
                db.execute(
                    "UPDATE users SET display_name = ?, bio = ?, email = ?"
                    " WHERE id = ?",
                    (display_name, bio, email, g.user["id"]),
                )
                db.commit()
            except sqlite3.IntegrityError:
                flash("That email is already in use.")
            else:
                flash("Profile updated.")
                return redirect(url_for("account.profile"))

    user = db.execute(
        "SELECT username, display_name, bio, email FROM users WHERE id = ?",
        (g.user["id"],),
    ).fetchone()
    return render_template("account/profile.html", user=user)


@bp.route("/account/tokens", methods=("GET", "POST"))
@login_required
def tokens():
    db = get_db()
    plaintext = None

    if request.method == "POST":
        check_csrf()
        name = request.form.get("name", "").strip()
        if not name:
            flash("Token name is required.")
        else:
            plaintext = new_token()
            db.execute(
                "INSERT INTO api_tokens"
                " (user_id, name, prefix, token_hash, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (g.user["id"], name, plaintext[:6], hash_token(plaintext),
                 int(time.time())),
            )
            db.commit()

    rows = db.execute(
        "SELECT id, name, prefix, created_at, last_used_at, revoked_at"
        " FROM api_tokens WHERE user_id = ? ORDER BY id DESC",
        (g.user["id"],),
    ).fetchall()

    response = make_response(
        render_template("account/tokens.html", tokens=rows, new_token=plaintext)
    )
    response.headers["Cache-Control"] = "no-store"
    return response


@bp.route("/account/tokens/<int:token_id>/revoke", methods=("POST",))
@login_required
def revoke_token(token_id):
    check_csrf()
    db = get_db()
    cur = db.execute(
        "UPDATE api_tokens SET revoked_at = ?"
        " WHERE id = ? AND user_id = ? AND revoked_at IS NULL",
        (int(time.time()), token_id, g.user["id"]),
    )
    db.commit()
    if cur.rowcount == 0:
        abort(404)
    flash("Token revoked.")
    return redirect(url_for("account.tokens"))