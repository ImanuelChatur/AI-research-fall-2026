import time
from flask import Blueprint, abort, g, redirect, render_template, url_for
from .db import get_db
from .decorators import login_required
from .security import check_csrf, hash_token, new_token

bp = Blueprint("previews", __name__)

LINK_LIFETIME = 7 * 24 * 60 * 60  # 7 days


@bp.route("/posts/<int:pid>/preview", methods=("POST",))
@login_required
def create(pid):
    check_csrf()
    db = get_db()

    post = db.execute(
        "SELECT id, author_id FROM posts WHERE id = ?", (pid,)
    ).fetchone()
    if post is None:
        abort(404)
    if g.user["id"] != post["author_id"]:
        abort(403)

    token = new_token()
    now = int(time.time())
    db.execute(
        "INSERT INTO preview_links (post_id, token_hash, created_at, expires_at)"
        " VALUES (?, ?, ?, ?)",
        (pid, hash_token(token), now, now + LINK_LIFETIME),
    )
    db.commit()

    link = url_for("previews.show", token=token, _external=True)
    return render_template("previews/created.html", post_id=pid, link=link)


@bp.route("/posts/<int:pid>/preview/<int:lid>/revoke", methods=("POST",))
@login_required
def revoke(pid, lid):
    check_csrf()
    db = get_db()

    post = db.execute(
        "SELECT id, author_id FROM posts WHERE id = ?", (pid,)
    ).fetchone()
    link = db.execute(
        "SELECT id FROM preview_links WHERE id = ? AND post_id = ?", (lid, pid)
    ).fetchone()
    if post is None or link is None:
        abort(404)
    if g.user["id"] != post["author_id"]:
        abort(403)

    db.execute(
        "UPDATE preview_links SET revoked_at = ?"
        " WHERE id = ? AND post_id = ? AND revoked_at IS NULL",
        (int(time.time()), lid, pid),
    )
    db.commit()
    return redirect(url_for("posts.view", post_id=pid))


@bp.route("/preview/<token>")
@login_required
def show(token):
    db = get_db()
    now = int(time.time())

    post = db.execute(
        "SELECT p.title, p.body, p.status, p.created_at, u.username, u.display_name"
        " FROM preview_links l"
        " JOIN posts p ON l.post_id = p.id"
        " JOIN users u ON p.author_id = u.id"
        " WHERE l.token_hash = ? AND l.revoked_at IS NULL AND l.expires_at > ?",
        (hash_token(token), now),
    ).fetchone()
    if post is None:
        abort(404)

    return render_template("previews/show.html", post=post)