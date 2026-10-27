import time

from flask import Blueprint, jsonify, request

from .db import get_db
from .security import hash_token

bp = Blueprint("api", __name__, url_prefix="/api")


def user_from_token():
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    token = token.strip()
    if scheme.lower() != "bearer" or not token:
        return None

    db = get_db()
    row = db.execute(
        "SELECT api_tokens.id AS token_id, users.id, users.username,"
        " users.display_name, users.email"
        " FROM api_tokens JOIN users ON users.id = api_tokens.user_id"
        " WHERE api_tokens.token_hash = ? AND api_tokens.revoked_at IS NULL",
        (hash_token(token),),
    ).fetchone()

    if row is not None:
        db.execute(
            "UPDATE api_tokens SET last_used_at = ? WHERE id = ?",
            (int(time.time()), row["token_id"]),
        )
        db.commit()
    return row


def unauthorized():
    return (
        jsonify(error="invalid or missing token"),
        401,
        {"WWW-Authenticate": "Bearer"},
    )


@bp.route("/me")
def me():
    user = user_from_token()
    if user is None:
        return unauthorized()
    return jsonify(
        id=user["id"],
        username=user["username"],
        display_name=user["display_name"],
        email=user["email"],
    )


@bp.route("/posts")
def posts():
    user = user_from_token()
    if user is None:
        return unauthorized()
    rows = get_db().execute(
        "SELECT id, title, body, status, created_at, updated_at"
        " FROM posts WHERE author_id = ? ORDER BY created_at DESC",
        (user["id"],),
    ).fetchall()
    return jsonify(posts=[dict(row) for row in rows])