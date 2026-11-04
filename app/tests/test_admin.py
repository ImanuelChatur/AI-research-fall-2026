from blog.db import get_db


def test_admin_pages_load(client, auth):
    auth.login("admin")
    for url in ("/admin/", "/admin/users", "/admin/comments", "/admin/audit"):
        assert client.get(url).status_code == 200


def test_admin_changes_role(client, auth, app):
    auth.login("admin")
    client.post("/admin/users/2/role", data={
        "role": "admin", "csrf_token": auth.csrf(),
    })
    with app.app_context():
        db = get_db()
        role = db.execute("SELECT role FROM users WHERE id = 2").fetchone()["role"]
        action = db.execute("SELECT action FROM audit_log").fetchone()["action"]
    assert role == "admin"
    assert action == "set_role:admin"


def test_admin_hides_comment(client, auth, app):
    with app.app_context():
        db = get_db()
        post_id = db.execute(
            "INSERT INTO posts (author_id, title, body, status, created_at, updated_at)"
            " VALUES (1, 'Hello', 'Body', 'published', 0, 0)"
        ).lastrowid
        comment_id = db.execute(
            "INSERT INTO comments (post_id, author_id, body, created_at)"
            " VALUES (?, 2, 'Rude comment', 0)",
            (post_id,),
        ).lastrowid
        db.commit()

    auth.login("admin")
    client.post(f"/admin/comments/{comment_id}/hide", data={"csrf_token": auth.csrf()})

    with app.app_context():
        hidden = get_db().execute(
            "SELECT hidden FROM comments WHERE id = ?", (comment_id,)
        ).fetchone()["hidden"]
    assert hidden == 1

def test_admin_unhides_comment(client, auth, app):
    auth.login("admin")
    client.post("/admin/comments/5/unhide", data={"csrf_token": auth.csrf()})
    with app.app_context():
        hidden = get_db().execute(
            "SELECT hidden FROM comments WHERE id = 5"
        ).fetchone()["hidden"]
    assert hidden == 0