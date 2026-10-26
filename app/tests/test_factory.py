def test_index(client):
    response = client.get("/")
    assert response.status_code == 200
    assert b"Blog" in response.data


def test_init_db_command(runner):
    result = runner.invoke(args=["init-db"])
    assert "Initialized" in result.output