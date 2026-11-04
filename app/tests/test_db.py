from blog.db import get_db


def test_seed_db_command(runner, app):
    result = runner.invoke(args=["seed-db", "--yes"])
    assert "seed data" in result.output
    with app.app_context():
        count = get_db().execute("SELECT COUNT(*) FROM users").fetchone()[0]
    assert count == 3