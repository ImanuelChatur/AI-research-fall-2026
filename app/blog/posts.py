import time
from flask import Blueprint, abort, g, render_template, request, redirect, url_for, flash
from .db import get_db
from .security import check_csrf
from .decorators import login_required

bp = Blueprint("posts", __name__)

PER_PAGE = 10

def time_left(seconds):
    if seconds <= 0:
        return "0 minutes"
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes = rem // 60

    parts = []
    if days:
        parts.append(f"{days} day{'s' if days != 1 else ''}")
    if hours:
        parts.append(f"{hours} hour{'s' if hours != 1 else ''}")
    if not days and not hours:
        parts.append(f"{minutes} minute{'s' if minutes != 1 else ''}")
    return " ".join(parts)

def paginate(page_arg, total):
    try:
        page = int(page_arg)
    except (TypeError, ValueError):
        page = 1
    pages = max(1, (total + PER_PAGE - 1) // PER_PAGE)
    page = min(max(page, 1), pages)
    return page, pages, (page - 1) * PER_PAGE


def home():
    db = get_db()
    total = db.execute(
        "SELECT COUNT(*) FROM posts WHERE status = 'published'"
    ).fetchone()[0]
    page, pages, offset = paginate(request.args.get("page"), total)

    rows = db.execute(
        "SELECT p.id, p.title, p.body, p.created_at, u.username, u.display_name"
        " FROM posts p JOIN users u ON p.author_id = u.id"
        " WHERE p.status = 'published'"
        " ORDER BY p.created_at DESC, p.id DESC LIMIT ? OFFSET ?",
        (PER_PAGE, offset),
    ).fetchall()
    return render_template("index.html", posts=rows, page=page, pages=pages)

@bp.route("/drafts")
@login_required
def drafts():
    db = get_db()
    my_drafts = db.execute(
        "SELECT id, title, body, created_at, updated_at FROM posts"
        " WHERE author_id = ? AND status = 'draft'"
        " ORDER BY updated_at DESC, id DESC",
        (g.user["id"],),
    ).fetchall()
    return render_template("posts/drafts.html", drafts=my_drafts)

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
    
    previews = []
    if g.user is not None and g.user["id"] == post["author_id"]:
        now = int(time.time())
        rows = db.execute(
            "SELECT id, expires_at FROM preview_links"
            " WHERE post_id = ? AND revoked_at IS NULL AND expires_at > ?"
            " ORDER BY created_at DESC",
            (post_id, now),
        ).fetchall()
        previews = [
            {"id": r["id"], "left": time_left(r["expires_at"] - now)} for r in rows
        ]
        
    return render_template("posts/view.html", post=post, comments=comments, previews=previews)

def clean_post_form():
    title = request.form.get("title", "").strip()
    body = request.form.get("body", "").strip()
    status = request.form.get("status", "draft")
    if status not in ("draft", "published"):
        status = "draft"
    if not title or len(title) > 200:
        return None, "Title is required (max 200 characters)."
    if not body or len(body) > 20000:
        return None, "Body is required (max 20000 characters)."
    return (title, body, status), None


@bp.route("/posts/new", methods=("GET", "POST"))
@login_required
def new():
    if request.method == "POST":
        check_csrf()
        values, error = clean_post_form()
        if error is None:
            title, body, status = values
            now = int(time.time())
            db = get_db()
            cur = db.execute(
                "INSERT INTO posts (author_id, title, body, status, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (g.user["id"], title, body, status, now, now),
            )
            db.commit()
            return redirect(url_for("posts.view", post_id=cur.lastrowid))
        flash(error)
    return render_template("posts/form.html", post=None, heading="New post")


@bp.route("/posts/<int:post_id>/edit", methods=("GET", "POST"))
@login_required
def edit(post_id):
    db = get_db()
    post = db.execute(
        "SELECT id, author_id, title, body, status FROM posts WHERE id = ?",
        (post_id,),
    ).fetchone()
    if post is None:
        abort(404)
    if g.user["id"] != post["author_id"]:
        abort(403)

    if request.method == "POST":
        check_csrf()
        values, error = clean_post_form()
        if error is None:
            title, body, status = values
            db.execute(
                "UPDATE posts SET title = ?, body = ?, status = ?, updated_at = ?"
                " WHERE id = ? AND author_id = ?",
                (title, body, status, int(time.time()), post_id, g.user["id"]),
            )
            db.commit()
            return redirect(url_for("posts.view", post_id=post_id))
        flash(error)
    return render_template("posts/form.html", post=post, heading="Edit post")


@bp.route("/posts/<int:post_id>/delete", methods=("POST",))
@login_required
def delete(post_id):
    check_csrf()
    db = get_db()
    post = db.execute(
        "SELECT id, author_id FROM posts WHERE id = ?", (post_id,)
    ).fetchone()
    if post is None:
        abort(404)
    if g.user["id"] != post["author_id"]:
        abort(403)

    db.execute(
        "DELETE FROM posts WHERE id = ? AND author_id = ?", (post_id, g.user["id"])
    )
    db.commit()
    return redirect(url_for("index"))