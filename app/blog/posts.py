import time
from flask import Blueprint, abort, g, render_template, request, redirect, url_for
from .db import get_db
from .security import check_csrf

bp = Blueprint("posts", __name__)

@bp.route("/posts/<int:post_id>")
def view(post_id):
    db = get_db()
    post = db.execute(
        "SELECT p.id, p.author_id, p.title, p.body, p.status, p.created_at,"
        " u.username, u.display_name"
        " FROM posts p JOIN users u ON p.author_id = u.id"
        " WHERE p.id = ?",
        (post_id,),
    ).fetchone()
    if post is None:
        abort(404)

    # drafts are visible to their owner only; everyone else gets 404
    if post["status"] != "published" and (
        g.user is None or g.user["id"] != post["author_id"]
    ):
        abort(404)
    comments = db.execute(
        "SELECT c.id, c.author_id, c.body, c.created_at, u.username, u.display_name"
        " FROM comments c JOIN users u ON c.author_id = u.id"
        " WHERE c.post_id = ? AND c.hidden = 0"
        " ORDER BY c.created_at, c.id",
        (post_id,),
    ).fetchall()

    return render_template("posts/view.html", post=post, comments=comments)

@bp.route("/posts", methods=("GET", "POST"))
def posts():
    db = get_db()

    if request.method == "POST":
        if g.user is None:
            return redirect(url_for("auth.login"))
        check_csrf()

        title = request.form["title"].strip()
        body = request.form["body"].strip()
        status = request.form.get("status", "draft")
        if status not in ("draft", "published"):
            status = "draft"

        if title and body:
            now = int(time.time())
            db.execute(
                "INSERT INTO posts (author_id, title, body, status, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (g.user["id"], title, body, status, now, now),
            )
            db.commit()
        return redirect(url_for("posts.posts"))

    all_posts = db.execute(
        "SELECT p.id, p.title, p.body, p.created_at, u.username, u.display_name"
        " FROM posts p JOIN users u ON p.author_id = u.id"
        " WHERE p.status = 'published'"
        " ORDER BY p.created_at DESC, p.id DESC"
    ).fetchall()
    return render_template("posts.html", posts=all_posts)