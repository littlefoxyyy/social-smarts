"""Labels on history entries, through real HTTP requests to the app."""

import pytest

from conftest import stored
from insights.database import DatabaseError
from test_server import SAFE, analyze, past, sign_in, start  # noqa: F401 (start is a fixture)


def label(client, entry, name, method="PUT"):
    return client.request(method, f"/api/history/{entry}/labels", json={"language": "id", "label": name}, headers=SAFE)


def questions(client, **query):
    return [item["question"] for item in past(client, **query)["items"]]


@pytest.fixture
def client(start):  # noqa: F811
    """Ana, with the entries c, b and a. client.entry holds their IDs."""
    client = start()
    for text in "abc":
        analyze(client, text=text, question=text)
    client.entry = {item["question"]: item["id"] for item in past(client)["items"]}
    return client


def test_entries_are_labelled_filtered_and_unlabelled(client):
    label(client, client.entry["a"], "Resep")
    label(client, client.entry["a"], "anak & sekolah/100%")
    assert label(client, client.entry["c"], "  resep\n").json() == {        # the first spelling is kept
        "entry": ["Resep"], "all": [{"name": "anak & sekolah/100%", "entries": 1}, {"name": "Resep", "entries": 2}]}
    label(client, client.entry["c"], "Resep")                              # twice changes nothing
    assert [i["labels"] for i in past(client)["items"]] == [["Resep"], [], ["anak & sekolah/100%", "Resep"]]
    assert questions(client, label="Resep") == ["c", "a"]
    assert questions(client, label="anak & sekolah/100%") == ["a"] and questions(client, label="lain") == []
    assert label(client, client.entry["a"], "Resep", "DELETE").json()["entry"] == ["anak & sekolah/100%"]
    label(client, client.entry["c"], "Resep", "DELETE")
    assert [i["name"] for i in client.get("/api/labels").json()] == ["anak & sekolah/100%"]


def test_filtered_pages_continue(client, monkeypatch):
    monkeypatch.setattr("insights.history.PAGE", 1)
    for name in "ac":
        label(client, client.entry[name], "x")
    first = past(client, label="x")
    second = past(client, label="x", after=first["next"])
    assert [i["question"] for i in first["items"] + second["items"]] == ["c", "a"] and second["next"] is None


def test_labels_belong_to_one_user(client, history):
    label(client, client.entry["a"], "Rahasia")
    sign_in(client, "user_budi")
    assert client.get("/api/labels").json() == []
    assert label(client, client.entry["a"], "Milik Budi").json() == {"entry": [], "all": []}
    label(client, client.entry["a"], "Rahasia", "DELETE")
    for user, code in (("user_ana", "AAAAAAAAAA"), ("user_budi", "BBBBBBBBBB")):
        history.database.query("INSERT INTO profiles VALUES (?, ?, ?)", user, code, user)
    history.database.query("INSERT INTO friend_links VALUES ('user_ana', 'user_budi'), ('user_budi', 'user_ana')")
    history.database.query("INSERT INTO shares VALUES ('user_ana', ?, 'user_budi')", client.entry["a"])
    [shared] = client.get("/api/shared").json()["items"]
    assert "labels" not in shared
    sign_in(client)
    assert past(client)["items"][2]["labels"] == ["Rahasia"]


def test_deleting_an_entry_deletes_its_labels(client, history):
    for entry in client.entry.values():
        label(client, entry, "Resep")
        client.delete(f"/api/history/{entry}", headers=SAFE)
    assert stored(history) == [] and history.database.query("SELECT * FROM entry_labels") == []


def test_bad_labels_and_outages_are_reported(client, history, monkeypatch):
    entry = client.entry["a"]
    for name in ("", " \n ", "x" * 31):
        reply = label(client, entry, name)
        assert reply.status_code == 422 and "Isi label" in reply.json()["error"]["id"]
    assert client.put(f"/api/history/{entry}/labels", json={"language": "id", "label": "x"}).status_code == 403
    assert label(client, "..", "x").status_code in (404, 405)

    def fail(*_):
        raise DatabaseError("offline")

    monkeypatch.setattr(history.database, "query", fail)
    assert "Periksa koneksi" in label(client, entry, "x").json()["error"]["id"]
    del client.headers["Authorization"]
    assert client.get("/api/labels").status_code == 401 and label(client, entry, "x").status_code == 401
