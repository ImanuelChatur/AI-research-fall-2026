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
    with app.app_context():
        init_db()
        get_db().executescript(DATA_SQL)
    yield app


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