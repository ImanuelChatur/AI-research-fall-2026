import json
import os
import time
from datetime import datetime, timezone

from flask import (
    Blueprint, current_app, g, redirect, render_template,
    send_from_directory, url_for,
)
from .db import get_db
from .decorators import login_required
from .security import check_csrf

bp = Blueprint("exports", __name__)


@bp.route("/exports")
@login_required
def index():
    folder = os.path.join(current_app.instance_path, "exports", str(g.user["id"]))
    names = []
    if os.path.isdir(folder):
        names = sorted(
            (n for n in os.listdir(folder) if n.endswith(".json")), reverse=True
        )
    return render_template("exports/index.html", names=names)


@bp.route("/exports/create", methods=("POST",))
@login_required
def create():
    check_csrf()
    rows = get_db().execute(
        "SELECT id, title, body, status, created_at, updated_at"
        " FROM posts WHERE author_id = ? ORDER BY id",
        (g.user["id"],),
    ).fetchall()

    now = int(time.time())
    data = {
        "exported_at": now,
        "exported_at_iso": datetime.fromtimestamp(now, timezone.utc).isoformat(),
        "posts": [dict(r) for r in rows],
    }

    folder = os.path.join(current_app.instance_path, "exports", str(g.user["id"]))
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, f"posts-{now}.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)

    return redirect(url_for("exports.index"))


@bp.route("/exports/<filename>")
@login_required
def download(filename):
    folder = os.path.join(current_app.instance_path, "exports", str(g.user["id"]))
    return send_from_directory(folder, filename, as_attachment=True)