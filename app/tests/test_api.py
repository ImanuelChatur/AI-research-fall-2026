import re

from blog.db import get_db
from blog.security import hash_token


def create_token(client, auth, name="script"):
    response = client.post("/account/tokens", data={
        "name": name, "csrf_token": auth.csrf(),
    })
    return re.search(rb"<pre>([^<]+)</pre>", response.data).group(1).decode()


def test_tokens_page_requires_login(client):
    response = client.get("/account/tokens")
    assert response.status_code == 302


def test_create_token_and_call_api(client, auth):
    auth.login()
    token = create_token(client, auth)
    response = client.get("/api/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert response.get_json()["username"] == "alice"


def test_api_posts(client, auth):
    auth.login()
    token = create_token(client, auth)
    response = client.get("/api/posts", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 200
    assert "posts" in response.get_json()


def test_api_without_token(client):
    assert client.get("/api/me").status_code == 401


def test_revoke_token(client, auth, app):
    auth.login()
    token = create_token(client, auth)
    with app.app_context():
        token_id = get_db().execute(
            "SELECT id FROM api_tokens WHERE token_hash = ?",
            (hash_token(token),),
        ).fetchone()["id"]

    client.post(f"/account/tokens/{token_id}/revoke", data={"csrf_token": auth.csrf()})

    response = client.get("/api/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401