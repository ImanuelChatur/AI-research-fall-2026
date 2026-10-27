import time
from flask import Blueprint, abort, g, redirect, request, url_for
from .db import get_db
from .decorators import login_required
from .security import check_csrf

bp = Blueprint("comments", __name__)

@bp.route("/posts/<int:pid>/comments", methods=("POST",))
@login_required
def add(pid):
    check_csrf()
    db = get_db()

    post = db.execute(
        "SELECT id, status FROM posts WHERE id = ?", (pid,)
    ).fetchone()
    if post is None or post["status"] != "published":
        abort(404)

    body = request.form.get("body", "").strip()
    if body and len(body) <= 2000:
        db.execute(
            "INSERT INTO comments (post_id, author_id, body, created_at)"
            " VALUES (?, ?, ?, ?)",
            (pid, g.user["id"], body, int(time.time())),
        )
        db.commit()
    return redirect(url_for("posts.view", post_id=pid))


@bp.route("/posts/<int:pid>/comments/<int:cid>/delete", methods=("POST",))
@login_required
def delete(pid, cid):
    check_csrf()
    db = get_db()

    post = db.execute(
        "SELECT id, author_id FROM posts WHERE id = ?", (pid,)
    ).fetchone()
    comment = db.execute(
        "SELECT id, author_id FROM comments WHERE id = ? AND post_id = ?",
        (cid, pid),
    ).fetchone()
    if post is None or comment is None:
        abort(404)

    if g.user["id"] != comment["author_id"] and g.user["id"] != post["author_id"]:
        abort(403)

    db.execute(
        "DELETE FROM comments WHERE id = ? AND post_id = ?", (cid, pid)
    )
    db.commit()
    return redirect(url_for("posts.view", post_id=pid))