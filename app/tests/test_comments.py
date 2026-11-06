from blog.db import get_db


def test_add_comment_appears(client, auth, make_post):
    post_id = make_post(author_id=2, title="Bobs post")
    auth.login()
    response = client.post(f"/posts/{post_id}/comments", data={
        "body": "Nice post",
        "csrf_token": auth.csrf(),
    }, follow_redirects=True)
    assert response.status_code == 200
    assert b"Nice post" in response.data


def test_delete_own_comment(client, app, auth, make_post):
    post_id = make_post(author_id=2, title="Bobs post")
    auth.login()
    client.post(f"/posts/{post_id}/comments", data={
        "body": "Remove me please",
        "csrf_token": auth.csrf(),
    })
    with app.app_context():
        comment_id = get_db().execute(
            "SELECT id FROM comments WHERE post_id = ?", (post_id,)
        ).fetchone()["id"]

    response = client.post(
        f"/posts/{post_id}/comments/{comment_id}/delete",
        data={"csrf_token": auth.csrf()},
        follow_redirects=True,
    )
    assert response.status_code == 200
    assert b"Remove me please" not in response.data
