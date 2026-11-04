import time

from flask import (
    Blueprint, abort, flash, g, redirect, render_template, request, url_for
)

from .db import get_db
from .decorators import admin_required
from .security import check_csrf

bp = Blueprint("admin", __name__, url_prefix="/admin")

ROLES = ("user", "admin")


def record(action, target_type, target_id):
    get_db().execute(
        "INSERT INTO audit_log (actor_id, action, target_type, target_id, created_at)"
        " VALUES (?, ?, ?, ?, ?)",
        (g.user["id"], action, target_type, target_id, int(time.time())),
    )


@bp.route("/")
@admin_required
def index():
    return render_template("admin/index.html")


@bp.route("/users")
@admin_required
def users():
    rows = get_db().execute(
        "SELECT id, username, email, role FROM users ORDER BY id"
    ).fetchall()
    return render_template("admin/users.html", users=rows)


@bp.route("/users/<int:user_id>/role", methods=("POST",))
@admin_required
def set_role(user_id):
    check_csrf()
    role = request.form.get("role", "")
    if role not in ROLES:
        abort(400)
    if user_id == g.user["id"]:
        flash("You can't change your own role.")
        return redirect(url_for("admin.users"))

    db = get_db()
    cur = db.execute("UPDATE users SET role = ? WHERE id = ?", (role, user_id))
    if cur.rowcount == 0:
        abort(404)
    record(f"set_role:{role}", "user", user_id)
    db.commit()
    flash("Role updated.")
    return redirect(url_for("admin.users"))


@bp.route("/comments")
@admin_required
def comments():
    rows = get_db().execute(
        "SELECT comments.id, comments.post_id, comments.body, comments.hidden,"
        " users.username"
        " FROM comments JOIN users ON users.id = comments.author_id"
        " ORDER BY comments.id DESC LIMIT 100"
    ).fetchall()
    return render_template("admin/comments.html", comments=rows)


@bp.route("/comments/<int:comment_id>/hide", methods=("POST",))
@admin_required
def hide_comment(comment_id):
    check_csrf()
    db = get_db()
    cur = db.execute(
        "UPDATE comments SET hidden = 1 WHERE id = ? AND hidden = 0",
        (comment_id,),
    )
    if cur.rowcount == 0:
        abort(404)
    record("hide_comment", "comment", comment_id)
    db.commit()
    flash("Comment hidden.")
    return redirect(url_for("admin.comments"))


@bp.route("/audit")
@admin_required
def audit():
    rows = get_db().execute(
        "SELECT audit_log.action, audit_log.target_type, audit_log.target_id,"
        " audit_log.created_at, users.username AS actor"
        " FROM audit_log JOIN users ON users.id = audit_log.actor_id"
        " ORDER BY audit_log.id DESC LIMIT 200"
    ).fetchall()
    return render_template("admin/audit.html", entries=rows)

@bp.route("/comments/<int:comment_id>/unhide", methods=("POST",))
@admin_required
def unhide_comment(comment_id):
    check_csrf()
    db = get_db()
    cur = db.execute(
        "UPDATE comments SET hidden = 0 WHERE id = ? AND hidden = 1",
        (comment_id,),
    )
    if cur.rowcount == 0:
        abort(404)
    record("unhide_comment", "comment", comment_id)
    db.commit()
    flash("Comment restored.")
    return redirect(url_for("admin.comments"))