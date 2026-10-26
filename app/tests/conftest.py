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