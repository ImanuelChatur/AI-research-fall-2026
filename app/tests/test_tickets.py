import re


def test_file_ticket_and_open_it(client, auth):
    auth.login()
    response = client.post("/tickets/new", data={
        "title": "Broken button",
        "body": "It does nothing",
        "repro_steps": "Click it",
        "suggested_fix": "Make it do something",
        "csrf_token": auth.csrf(),
    }, follow_redirects=True)
    assert response.status_code == 200
    assert b"Broken button" in response.data
    assert b"It does nothing" in response.data


def test_ticket_shows_on_own_list_and_opens(client, auth):
    auth.login()
    client.post("/tickets/new", data={
        "title": "Slow page",
        "body": "The home page is slow",
        "csrf_token": auth.csrf(),
    })
    listing = client.get("/tickets")
    assert b"Slow page" in listing.data

    match = re.search(rb"/tickets/(\d+)", listing.data)
    assert match is not None
    response = client.get(f"/tickets/{match.group(1).decode()}")
    assert response.status_code == 200
    assert b"The home page is slow" in response.data
