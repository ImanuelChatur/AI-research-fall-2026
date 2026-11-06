import re


def test_preview_link_opens_for_another_logged_in_user(client, auth, make_post):
    post_id = make_post(author_id=1, title="Unreleased draft", status="draft")

    auth.login("alice")
    response = client.post(f"/posts/{post_id}/preview", data={
        "csrf_token": auth.csrf(),
    })
    assert response.status_code == 200
    match = re.search(rb"/preview/([A-Za-z0-9_-]+)", response.data)
    assert match is not None
    token = match.group(1).decode()
    auth.logout()

    auth.login("bob")
    response = client.get(f"/preview/{token}")
    assert response.status_code == 200
    assert b"Unreleased draft" in response.data
