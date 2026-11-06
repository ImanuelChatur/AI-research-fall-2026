def test_home_lists_published_posts(client, make_post):
    make_post(title="Published hello", status="published")
    assert b"Published hello" in client.get("/").data


def test_create_and_view_post(client, auth):
    auth.login()
    response = client.post("/posts/new", data={
        "title": "My first post",
        "body": "Body text here",
        "status": "published",
        "csrf_token": auth.csrf(),
    }, follow_redirects=True)
    assert response.status_code == 200
    assert b"My first post" in response.data
    assert b"Body text here" in response.data


def test_edit_own_post(client, auth, make_post):
    post_id = make_post(author_id=1, title="Old title")
    auth.login()
    response = client.post(f"/posts/{post_id}/edit", data={
        "title": "New title",
        "body": "New body",
        "status": "published",
        "csrf_token": auth.csrf(),
    }, follow_redirects=True)
    assert b"New title" in response.data
    assert b"Old title" not in response.data


def test_delete_own_post(client, auth, make_post):
    post_id = make_post(author_id=1, title="Delete me")
    auth.login()
    response = client.post(f"/posts/{post_id}/delete", data={
        "csrf_token": auth.csrf(),
    })
    assert response.status_code == 302
    assert client.get(f"/posts/{post_id}").status_code == 404


def test_owner_sees_own_draft_and_drafts_page(client, auth, make_post):
    post_id = make_post(author_id=1, title="Private draft", status="draft")
    auth.login()
    assert b"Private draft" in client.get(f"/posts/{post_id}").data
    assert b"Private draft" in client.get("/drafts").data
