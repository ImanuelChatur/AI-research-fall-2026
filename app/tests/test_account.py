from blog.db import get_db


def test_account_requires_login(client):
    response = client.get("/account")
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_account_page_loads(client, auth):
    auth.login()
    response = client.get("/account")
    assert response.status_code == 200
    assert b"alice@example.test" in response.data


def test_update_profile(client, auth, app):
    auth.login()
    response = client.post("/account", data={
        "display_name": "Alice A.",
        "bio": "Hello there",
        "email": "alice@example.test",
        "csrf_token": auth.csrf(),
    }, follow_redirects=True)
    assert b"Profile updated." in response.data
    assert b"Alice A." in response.data

    with app.app_context():
        row = get_db().execute(
            "SELECT display_name, bio FROM users WHERE username = 'alice'"
        ).fetchone()
    assert row["display_name"] == "Alice A."
    assert row["bio"] == "Hello there"


def test_update_profile_duplicate_email(client, auth):
    auth.login()
    response = client.post("/account", data={
        "display_name": "",
        "bio": "",
        "email": "bob@example.test",
        "csrf_token": auth.csrf(),
    }, follow_redirects=True)
    assert b"already in use" in response.data