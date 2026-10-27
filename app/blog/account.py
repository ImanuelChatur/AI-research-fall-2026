import sqlite3

from flask import Blueprint, request, flash, redirect, url_for, render_template, g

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