from blog.db import get_db


def test_register(client, app, auth):
    response = client.post("/register", data={
        "username": "carol", "email": "carol@example.test",
        "password": "password123", "csrf_token": auth.csrf(),
    })
    assert response.status_code == 302
    with app.app_context():
        row = get_db().execute(
            "SELECT id FROM users WHERE username = 'carol'"
        ).fetchone()
    assert row is not None


def test_register_duplicate_username(client, auth):
    response = client.post("/register", data={
        "username": "alice", "email": "new@example.test",
        "password": "password123", "csrf_token": auth.csrf(),
    }, follow_redirects=True)
    assert b"already taken" in response.data


def test_login_and_logout(client, auth):
    auth.login()
    assert b"alice" in client.get("/").data
    auth.logout()
    assert b"Log in" in client.get("/").data