import time
from pathlib import Path

import pytest

from blog import create_app
from blog.db import get_db, init_db

DATA_SQL = (Path(__file__).parent / "data.sql").read_text(encoding="utf8")


@pytest.fixture
def app(tmp_path):
    app = create_app({
        "TESTING": True,
        "DATABASE": str(tmp_path / "test.sqlite"),
        "SECRET_KEY": "test-secret",
    })
    # keep files written under instance/ (exports) out of the real instance folder
    app.instance_path = str(tmp_path / "instance")
    with app.app_context():
        init_db()
        get_db().executescript(DATA_SQL)
    yield app


@pytest.fixture
def make_post(app):
    """Insert a post straight into the test database and return its id.

    Seed users: alice = 1, bob = 2, admin = 3.
    """
    def _make(author_id=1, title="A post", body="Some body text", status="published"):
        now = int(time.time())
        with app.app_context():
            db = get_db()
            cur = db.execute(
                "INSERT INTO posts (author_id, title, body, status, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (author_id, title, body, status, now, now),
            )
            db.commit()
            return cur.lastrowid
    return _make


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def runner(app):
    return app.test_cli_runner()


class AuthActions:
    def __init__(self, client):
        self._client = client

    def csrf(self):
        with self._client.session_transaction() as sess:
            return sess.setdefault("csrf_token", "test-csrf-token")

    def login(self, username="alice", password="password"):
        return self._client.post("/login", data={
            "username": username,
            "password": password,
            "csrf_token": self.csrf(),
        })

    def logout(self):
        return self._client.post("/logout", data={"csrf_token": self.csrf()})


@pytest.fixture
def auth(client):
    return AuthActions(client)