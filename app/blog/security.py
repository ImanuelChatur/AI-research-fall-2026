import hashlib
import hmac
import secrets
from urllib.parse import urlsplit

from flask import abort, request, session


def csrf_token():
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)
    return session["csrf_token"]


def check_csrf():
    expected = session.get("csrf_token", "")
    submitted = request.form.get("csrf_token", "")
    if not expected or not submitted:
        abort(400)
    if not hmac.compare_digest(expected.encode(), submitted.encode()):
        abort(400)


def is_safe_next(url):
    if not url or not url.startswith("/") or url.startswith("//"):
        return False
    if "\\" in url or any(ch.isspace() or ord(ch) < 32 for ch in url):
        return False
    parts = urlsplit(url)
    return not parts.scheme and not parts.netloc


def new_token():
    return secrets.token_urlsafe(32)


def hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()