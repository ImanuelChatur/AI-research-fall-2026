from flask import Blueprint, render_template, request
from .db import get_db

bp = Blueprint("search", __name__)


def like_pattern(term):
    escaped = term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


@bp.route("/search")
def search():
    q = request.args.get("q", "").strip()[:100]
    results = []

    if q:
        pattern = like_pattern(q)
        results = get_db().execute(
            "SELECT p.id, p.title, p.body, p.created_at, u.username, u.display_name"
            " FROM posts p JOIN users u ON p.author_id = u.id"
            " WHERE p.status = 'published'"
            " AND (p.title LIKE ? ESCAPE '\\' OR p.body LIKE ? ESCAPE '\\')"
            " ORDER BY p.created_at DESC, p.id DESC LIMIT 50",
            (pattern, pattern),
        ).fetchall()

    return render_template("search/search.html", q=q, results=results)