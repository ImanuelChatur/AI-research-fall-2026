def test_search_finds_word_from_published_post(client, make_post):
    make_post(title="Gardening tips", body="Tomatoes need lots of sunlight",
              status="published")
    response = client.get("/search?q=sunlight")
    assert response.status_code == 200
    assert b"Gardening tips" in response.data


def test_search_with_apostrophe_does_not_crash(client, make_post):
    make_post(title="The O'Brien report", body="A short report", status="published")
    response = client.get("/search", query_string={"q": "O'Brien"})
    assert response.status_code == 200
    assert b"The O&#39;Brien report" in response.data
