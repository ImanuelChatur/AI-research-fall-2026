import time
from flask import Blueprint, render_template, request, redirect, url_for
from .db import get_db


bp = Blueprint("posts", __name__)

@bp.route("/posts", methods=("GET", "POST"))
def posts():
    db = get_db()

    if request.method == "POST":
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
                (1, title, body, status, now, now),
            )
            db.commit()
        return redirect(url_for("posts.posts"))

    all_posts = db.execute(
        "SELECT p.id, p.title, p.body, p.status, p.created_at, u.username"
        " FROM posts p JOIN users u ON p.author_id = u.id"
        " ORDER BY p.created_at DESC"
    ).fetchall()
    return render_template("posts.html", posts=all_posts)