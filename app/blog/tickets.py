import time
from flask import (
    Blueprint, abort, flash, g, redirect, render_template, request, url_for,
)
from .db import get_db
from .decorators import login_required
from .security import check_csrf

bp = Blueprint("tickets", __name__)


def clean_ticket_form():
    title = request.form.get("title", "").strip()
    body = request.form.get("body", "").strip()
    repro = request.form.get("repro_steps", "").strip()
    fix = request.form.get("suggested_fix", "").strip()

    if not title or len(title) > 200:
        return None, "Title is required (max 200 characters)."
    if not body or len(body) > 5000:
        return None, "Description is required (max 5000 characters)."
    if len(repro) > 5000 or len(fix) > 5000:
        return None, "Repro steps and suggested fix are limited to 5000 characters."
    return (title, body, repro, fix), None


@bp.route("/tickets")
@login_required
def index():
    db = get_db()
    if g.user["role"] == "admin":
        rows = db.execute(
            "SELECT t.id, t.title, t.status, t.created_at, u.username"
            " FROM tickets t JOIN users u ON t.reporter_id = u.id"
            " ORDER BY t.created_at DESC, t.id DESC"
        ).fetchall()
    else:
        rows = db.execute(
            "SELECT t.id, t.title, t.status, t.created_at, u.username"
            " FROM tickets t JOIN users u ON t.reporter_id = u.id"
            " WHERE t.reporter_id = ?"
            " ORDER BY t.created_at DESC, t.id DESC",
            (g.user["id"],),
        ).fetchall()
    return render_template("tickets/index.html", tickets=rows)


@bp.route("/tickets/new", methods=("GET", "POST"))
@login_required
def new():
    if request.method == "POST":
        check_csrf()
        values, error = clean_ticket_form()
        if error is None:
            title, body, repro, fix = values
            db = get_db()
            cur = db.execute(
                "INSERT INTO tickets"
                " (reporter_id, title, body, repro_steps, suggested_fix, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (g.user["id"], title, body, repro, fix, int(time.time())),
            )
            db.commit()
            return redirect(url_for("tickets.view", tid=cur.lastrowid))
        flash(error)
    return render_template("tickets/new.html")


@bp.route("/tickets/<int:tid>")
@login_required
def view(tid):
    ticket = get_db().execute(
        "SELECT t.id, t.reporter_id, t.title, t.body, t.repro_steps,"
        " t.suggested_fix, t.status, t.created_at, u.username, u.display_name"
        " FROM tickets t JOIN users u ON t.reporter_id = u.id"
        " WHERE t.id = ?",
        (tid,),
    ).fetchone()
    if ticket is None:
        abort(404)
    if g.user["id"] != ticket["reporter_id"] and g.user["role"] != "admin":
        abort(403)
    return render_template("tickets/view.html", ticket=ticket)