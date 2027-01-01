"""The hub answers in the language that is asked for, and knows English for everything it says."""
import ast
import re
from pathlib import Path

import pytest

from hub import app, db, destinations, panels, words

PERSIAN = re.compile("[\u0600-\u06ff]")


@pytest.fixture(autouse=True)
def no_request():
    words.ask(None)


def spoken():
    """Every Persian text in the hub's code; a value inside an f-string reads as X."""
    for path in Path(app.__file__).parent.glob("*.py"):
        if path.name == "words.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        inside = {id(part) for node in ast.walk(tree) if isinstance(node, ast.JoinedStr) for part in node.values}
        for node in ast.walk(tree):
            if isinstance(node, ast.JoinedStr):
                text = "".join(part.value if isinstance(part, ast.Constant) else "X" for part in node.values)
            elif isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in inside:
                text = node.value
            else:
                continue
            if PERSIAN.search(text):
                yield path.name, text


def test_everything_has_english(data):
    found = list(spoken())
    assert len(found) > 80
    db.set_setting("language", "en")
    assert [item for item in found if PERSIAN.search(words.say(item[1]))] == []
    for panel in panels.agent.PANELS:
        assert not PERSIAN.search(" ".join([panels.title(panel), *panels.restore_steps(panel)]))
    known = {text.removesuffix(".") for _, text in found}
    unused = [text for text in words.EN if text not in known and not any(k.startswith(text) for k in known)]
    assert unused == []


def test_placeholders_survive(data):
    for persian, english in words.EN.items():
        assert sorted(re.findall(r"{\w+}", persian)) == sorted(re.findall(r"{\w+}", english))


def test_an_error_stored_in_persian_reads_in_both(client):
    ident = db.insert("servers", name="مرزبان", mode="ssh", address="203.0.113.1", interval_minutes=60, created_at=1,
                      last_error="اتصال SSH برقرار نشد: timed out")
    path = f"/api/servers/{ident}"
    english = client.get(path, headers={"X-Language": "en"}).json()
    assert english["last_error"] == "Could not connect over SSH: timed out"
    assert english["name"] == "مرزبان"  # what the operator typed is never translated
    assert client.get(path, headers={"X-Language": "fa"}).json()["last_error"].startswith("اتصال SSH")
    assert client.get(path, headers={"X-Language": "xx"}).json()["last_error"].startswith("اتصال SSH")
    answer = client.get("/api/servers/999", headers={"X-Language": "en"})
    assert answer.json()["detail"]["message"] == "This server was not found"


def test_messages_follow_the_panels_language(client):
    assert db.setting("language") == "fa"
    assert client.patch("/api/settings", json={"language": "xx"}).status_code == 422
    assert client.patch("/api/settings", json={"language": "en"}).json()["language"] == "en"
    backup = {"created_at": 1798828072, "size": 2048, "panel": "marzban", "flavour": "", "panel_version": "0.8.4",
              "counts": '{"users": 12}'}
    words.ask(None)
    text = destinations.caption({"discreet": 0}, {"name": "Berlin"}, backup, "ab", 1, 2, True)
    assert not PERSIAN.search(text) and "Marzban 0.8.4" in text and "12 users" in text and "Part 1 of 2" in text
    assert "2027-01-01 " in text
    db.set_setting("language", "fa")
    assert "مرزبان" in destinations.caption({"discreet": 0}, {"name": "Berlin"}, backup, "ab", 1, 2, True)


def test_the_login_sets_the_language(client):
    from conftest import PASSWORD
    body = {"username": "admin", "password": PASSWORD}
    client.post("/api/login", json=body)
    assert db.setting("language") == "fa"
    client.post("/api/login", json=body, headers={"X-Language": "en"})
    assert db.setting("language") == "en"
