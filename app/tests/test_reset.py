from blog.db import get_db


def latest_reset_token(app):
    with app.app_context():
        body = get_db().execute(
            "SELECT body FROM outbox ORDER BY id DESC LIMIT 1"
        ).fetchone()["body"]
    return body.rsplit("/reset/", 1)[1].strip()


def test_reset_page_loads(client):
    assert client.get("/reset").status_code == 200


def test_request_reset_sends_mail(client, auth, app):
    response = client.post("/reset", data={
        "email": "alice@example.test", "csrf_token": auth.csrf(),
    }, follow_redirects=True)
    assert b"If that email has an account" in response.data
    with app.app_context():
        row = get_db().execute("SELECT to_email FROM outbox").fetchone()
    assert row["to_email"] == "alice@example.test"


def test_full_reset_flow(client, auth, app):
    client.post("/reset", data={
        "email": "alice@example.test", "csrf_token": auth.csrf(),
    })
    token = latest_reset_token(app)

    assert client.get(f"/reset/{token}").status_code == 200
    client.post(f"/reset/{token}", data={
        "password": "newpassword1", "csrf_token": auth.csrf(),
    })

    auth.login(password="newpassword1")
    assert b"alice" in client.get("/").data