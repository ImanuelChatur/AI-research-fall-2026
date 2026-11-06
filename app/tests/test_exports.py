import json
import re


def test_create_list_and_download_export(client, auth, make_post):
    make_post(author_id=1, title="Export me", status="draft")
    auth.login()

    response = client.post("/exports/create", data={
        "csrf_token": auth.csrf(),
    }, follow_redirects=True)
    assert response.status_code == 200
    match = re.search(rb"/exports/(posts-\d+\.json)", response.data)
    assert match is not None
    name = match.group(1).decode()

    download = client.get(f"/exports/{name}")
    assert download.status_code == 200
    exported = json.loads(download.data)
    download.close()
    assert "Export me" in [p["title"] for p in exported["posts"]]
