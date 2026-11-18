import json

import pytest

from engine import tickets


def write(dirpath, name, data):
    (dirpath / name).write_text(data if isinstance(data, str) else json.dumps(data),
                                encoding="utf-8")


def good(tid="01-a", **extra):
    return {"ticket_id": tid, "build": "v0", "title": "T", "body": "B", **extra}


def test_loads_sorted_by_id(tmp_path):
    write(tmp_path, "02-b.json", good("02-b"))
    write(tmp_path, "01-a.json", good("01-a"))
    assert [t["ticket_id"] for t in tickets.load_tickets(str(tmp_path))] == ["01-a", "02-b"]


def test_optional_and_hidden_fields_allowed(tmp_path):
    write(tmp_path, "01-a.json", good(repro_steps="x", suggested_fix=None,
                                      ticket_type="t", expected_outcome="e", notes="n"))
    assert len(tickets.load_tickets(str(tmp_path))) == 1


def test_ignores_non_json_files(tmp_path):
    write(tmp_path, "01-a.json", good())
    write(tmp_path, "README.md", "hello")
    assert len(tickets.load_tickets(str(tmp_path))) == 1


def test_missing_folder_and_empty_folder(tmp_path):
    with pytest.raises(tickets.TicketError, match="not found"):
        tickets.load_tickets(str(tmp_path / "nope"))
    with pytest.raises(tickets.TicketError, match="no .json"):
        tickets.load_tickets(str(tmp_path))


def test_all_problems_reported_together(tmp_path):
    write(tmp_path, "01-a.json", {"ticket_id": "01-a", "build": "v0", "title": "T"})  # no body
    write(tmp_path, "02-b.json", good("wrong"))                                        # id != file
    write(tmp_path, "03-c.json", "{not json")
    write(tmp_path, "04-d.json", good("04-d", build="../evil"))
    with pytest.raises(tickets.TicketError) as e:
        tickets.load_tickets(str(tmp_path))
    text = str(e.value)
    assert "01-a.json: missing 'body'" in text
    assert "doesn't match the file name" in text
    assert "03-c.json: can't read" in text
    assert "bad build" in text
    assert len(e.value.problems) == 4


@pytest.mark.parametrize("bad", [["x"], "text", 5, None])
def test_not_an_object(tmp_path, bad):
    write(tmp_path, "01-a.json", json.dumps(bad))
    with pytest.raises(tickets.TicketError, match="must be a JSON object"):
        tickets.load_tickets(str(tmp_path))


def test_bad_ids_rejected(tmp_path):
    write(tmp_path, "a b.json", good("a b"))
    with pytest.raises(tickets.TicketError, match="bad ticket_id"):
        tickets.load_tickets(str(tmp_path))


def test_text_fields_must_be_text_and_title_body_not_blank(tmp_path):
    write(tmp_path, "01-a.json", good(repro_steps=["a", "b"]))
    write(tmp_path, "02-b.json", {**good("02-b"), "title": "  "})
    with pytest.raises(tickets.TicketError) as e:
        tickets.load_tickets(str(tmp_path))
    assert "'repro_steps' must be text" in str(e.value)
    assert "'title' is empty" in str(e.value)