"""Friends and shared history entries, through real HTTP requests to the app."""

import pytest

from conftest import stored
from insights.database import DatabaseError
from test_server import SAFE, analyze, open_past, past, sign_in, start, wait  # noqa: F401 (start is a fixture)


def name(client, value):
    return client.put("/api/friends/name", json={"language": "id", "name": value}, headers=SAFE)


def add(client, code):
    return client.post("/api/friends", json={"language": "id", "code": code}, headers=SAFE)


def overview(client):
    return client.get("/api/friends").json()


def share(client, entry, code, method="PUT"):
    return client.request(method, f"/api/history/{entry}/shares/{code}", headers=SAFE)


def shared(client):
    return client.get("/api/shared").json()["items"]


def open_shared(client, entry):
    assert client.post(f"/api/shared/{entry}/open", headers=SAFE).status_code == 202
    return wait(client)


@pytest.fixture
def pair(start):  # noqa: F811
    """Ana and Budi, each with a name and code, not friends yet. Ends signed in as Ana."""
    client = start()
    client.code = {}
    for user, shown in (("user_budi", "Budi"), ("user_ana", "Ana")):
        sign_in(client, user)
        client.code[user] = name(client, shown).json()["me"]["code"]
    return client


@pytest.fixture
def friends(pair):
    add(pair, pair.code["user_budi"])
    sign_in(pair, "user_budi")
    add(pair, pair.code["user_ana"])
    sign_in(pair)
    return pair


def test_request_is_accepted_and_ended(pair):
    ana, budi = ({"code": pair.code[f"user_{n.lower()}"], "name": n} for n in ("Ana", "Budi"))
    assert add(pair, f" {budi['code'].lower()} ").json() == {"me": ana, "friends": [], "requests": [], "sent": [budi]}
    assert add(pair, budi["code"]).json()["sent"] == [budi]           # asking twice changes nothing
    sign_in(pair, "user_budi")
    assert overview(pair)["requests"] == [ana] and overview(pair)["friends"] == []
    assert add(pair, ana["code"]).json() == {"me": budi, "friends": [ana], "requests": [], "sent": []}
    assert pair.delete(f"/api/friends/{ana['code']}", headers=SAFE).json()["friends"] == []
    sign_in(pair)
    assert overview(pair) == {"me": ana, "friends": [], "requests": [], "sent": []}


def test_names_and_codes_are_checked(pair):
    code = pair.code["user_ana"]
    for reply, problem in (
        (add(pair, "AAAAA-AAAAA"), "Tidak ada"), (add(pair, ""), "Tidak ada"), (add(pair, code), "kode Anda sendiri"),
        (name(pair, " \n "), "Isi nama"), (name(pair, "x" * 41), "Isi nama"),
    ):
        assert reply.status_code == 422 and problem in reply.json()["error"]["id"]
    assert name(pair, " Ana\u202e  \nB ").json()["me"] == {"code": code, "name": "Ana B"}      # the code stays
    sign_in(pair, "user_cici")
    assert overview(pair)["me"] is None and add(pair, code).status_code == 422


def test_shared_entry_is_opened_and_a_follow_up_makes_a_copy(friends):
    before = analyze(friends, text="Promo Rp300.000", question="Berapa?")
    [item] = past(friends)["items"]
    assert item["shares"] == 0
    assert share(friends, item["id"], friends.code["user_budi"]).json() == [friends.code["user_budi"]]
    assert past(friends)["items"][0]["shares"] == 1
    sign_in(friends, "user_budi")
    [found] = shared(friends)
    assert (found["id"], found["shared_by"], found["question"]) == (item["id"], "Ana", "Berapa?")
    assert past(friends)["items"] == []
    state = open_shared(friends, item["id"])
    assert state["shared_by"] == "Ana" and state["results"] == before["results"]
    assert "user_ana" not in str(state) + str(found) + str(overview(friends))
    friends.post("/api/ask", json={"language": "id", "question": "Lalu?"}, headers=SAFE)
    assert wait(friends)["shared_by"] is None
    assert past(friends)["items"][0]["answers"] == 2 and past(friends)["items"][0]["id"] != item["id"]
    sign_in(friends)
    assert past(friends)["items"][0]["answers"] == 1                  # Ana's entry did not change


def test_only_the_owner_can_share_and_only_with_friends(pair):
    analyze(pair, text="Rahasia")
    [item] = past(pair)["items"]
    budi = pair.code["user_budi"]
    assert share(pair, item["id"], budi).status_code == 422
    add(pair, budi)                                                    # a request alone is not enough
    assert share(pair, item["id"], budi).status_code == 422
    sign_in(pair, "user_budi")
    assert shared(pair) == [] and open_shared(pair, item["id"])["error"]["code"] == "share_ended"
    add(pair, pair.code["user_ana"])
    share(pair, item["id"], pair.code["user_ana"])                     # Budi cannot share Ana's entry
    share(pair, item["id"], budi)
    assert shared(pair) == []
    assert pair.put(f"/api/history/{item['id']}/shares/{budi}").status_code == 403


@pytest.mark.parametrize("ending", ["unshare", "unfriend", "unfriended", "delete"])
def test_access_ends(friends, history, ending):
    analyze(friends, text="Halo")
    [item] = past(friends)["items"]
    ana, budi = friends.code["user_ana"], friends.code["user_budi"]
    share(friends, item["id"], budi)
    sign_in(friends, "user_budi")
    assert len(shared(friends)) == 1
    # The friend can neither delete nor withdraw the owner's entry.
    friends.delete(f"/api/history/{item['id']}", headers=SAFE)
    share(friends, item["id"], budi, "DELETE")
    assert len(shared(friends)) == 1 and open_shared(friends, item["id"])["post"]
    if ending == "unfriended":
        friends.delete(f"/api/friends/{ana}", headers=SAFE)
    sign_in(friends)
    if ending == "unshare":
        assert share(friends, item["id"], budi, "DELETE").json() == []
    elif ending == "unfriend":
        friends.delete(f"/api/friends/{budi}", headers=SAFE)
    elif ending == "delete":
        friends.delete(f"/api/history/{item['id']}", headers=SAFE)
        assert stored(history) == []
    assert history.database.query("SELECT * FROM shares") == []
    sign_in(friends, "user_budi")
    assert shared(friends) == []
    state = open_shared(friends, item["id"])
    assert state["error"]["code"] == "share_ended" and state["post"] is None


def test_friends_need_login_and_report_an_outage(friends, history, monkeypatch):
    def fail(*_):
        raise DatabaseError("offline")

    monkeypatch.setattr(history.database, "query", fail)
    reply = friends.get("/api/friends")
    assert reply.status_code == 422 and "Periksa koneksi" in reply.json()["error"]["id"]
    assert friends.get("/api/shared").status_code == 502
    del friends.headers["Authorization"]
    for method, path in (("GET", "/api/friends"), ("POST", "/api/friends"), ("GET", "/api/shared")):
        assert friends.request(method, path, headers=SAFE).status_code == 401
