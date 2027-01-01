"""Groups and the entries shared in them, through real HTTP requests to the app."""

import pytest

from insights.database import DatabaseError
from test_friends import add, name
from test_server import SAFE, analyze, past, sign_in, start, wait  # noqa: F401 (start is a fixture)

NO_GROUP = "0" * 16


def send(client, method, path, **data):
    return client.request(method, f"/api/groups{path}", headers=SAFE, **({"json": {"language": "id"} | data} if data else {}))


def refused(reply, problem):
    assert reply.status_code == 422, reply.text
    assert problem in reply.json()["error"]["id"]
    return True


def overview(client):
    return client.get("/api/groups").json()


def found(client, words=""):
    return [g["name"] for g in client.get("/api/groups/find", params={"words": words}).json()["items"]]


def posts(client, group):
    return client.get(f"/api/groups/{group}/posts").json()["items"]


def share(client, entry, group, method="PUT"):
    return client.request(method, f"/api/history/{entry}/groups/{group}", headers=SAFE)


def open_post(client, group, post):
    assert send(client, "POST", f"/{group}/posts/{post}/open").status_code == 202
    return wait(client)


def member(client, group, who):
    return next(p["id"] for p in client.get(f"/api/groups/{group}").json()["people"] if p["name"] == who)


@pytest.fixture
def client(start):  # noqa: F811
    """Ana, Budi and Cici, who have names and codes but are not friends. Signed in as Ana."""
    client = start()
    client.code = {}
    for shown in ("Budi", "Cici", "Ana"):
        sign_in(client, f"user_{shown.lower()}")
        client.code[shown] = name(client, shown).json()["me"]["code"]
    return client


@pytest.fixture
def make(client):
    def build(**options):
        sign_in(client)
        reply = send(client, "POST", "", name="Resep", **options)
        assert reply.status_code == 200, reply.text
        return reply.json()["id"]

    return build


@pytest.fixture
def shared(client, make):
    """A public group of Ana and Budi, with one entry Ana shared. Signed in as Budi."""
    group = make()
    client.state = analyze(client, text="Promo Rp300.000", question="Berapa?")
    client.entry = past(client)["items"][0]["id"]
    assert share(client, client.entry, group).json() == [group]
    sign_in(client, "user_budi")
    send(client, "POST", f"/{group}/members")
    client.post_id = posts(client, group)[0]["id"]
    return group


def test_groups_are_public_by_default_and_joined_without_approval(client, make):
    group = make()
    assert client.get(f"/api/groups/{group}").json()["private"] is False and found(client) == []
    sign_in(client, "user_budi")
    assert found(client) == ["Resep"] and found(client, "rES") == ["Resep"] and found(client, "%") == []
    assert refused(client.get(f"/api/groups/{group}"), "bukan anggotanya")          # seen only after joining
    joined = send(client, "POST", f"/{group}/members").json()
    assert [(p["name"], p["author"], p["you"]) for p in joined["people"]] == [("Ana", True, False), ("Budi", False, True)]
    assert joined["own"] is False and joined["can_invite"] is True
    send(client, "POST", f"/{group}/members")                                       # twice changes nothing
    [mine] = overview(client)["mine"]
    assert mine == {"id": group, "name": "Resep", "private": False, "author": "Ana", "members": 2} and found(client) == []


def test_private_group_is_hidden_and_needs_an_invitation(client, make):
    group = make(private=True)
    sign_in(client, "user_budi")
    assert found(client) == []
    assert refused(send(client, "POST", f"/{group}/members"), "tidak ada")
    # The same answer as for a group that does not exist, so nobody learns that it does.
    assert send(client, "POST", f"/{group}/members").json() == send(client, "POST", f"/{NO_GROUP}/members").json()
    sign_in(client)
    shown = send(client, "POST", f"/{group}/invitations", code=client.code["Budi"]).json()
    assert [p["name"] for p in shown["invited"]] == ["Budi"] and len(shown["people"]) == 1
    sign_in(client, "user_budi")
    [invitation] = overview(client)["invitations"]
    assert (invitation["name"], invitation["invited_by"], invitation["members"]) == ("Resep", "Ana", 1)
    assert client.get(f"/api/groups/{group}").status_code == 422                     # an invitation alone shows nothing
    assert send(client, "POST", f"/{group}/members").json()["members"] == 2
    assert refused(send(client, "POST", f"/{group}/invitations", code=client.code["Cici"]), "Hanya pembuat")
    sign_in(client, "user_cici")
    assert overview(client)["invitations"] == []


def test_members_invite_to_a_public_group_and_invitations_can_be_declined_or_withdrawn(client, make):
    group = make()
    sign_in(client, "user_budi")
    assert refused(send(client, "POST", f"/{group}/invitations", code=client.code["Cici"]), "bukan anggotanya")
    send(client, "POST", f"/{group}/members")
    assert send(client, "POST", f"/{group}/invitations", code=client.code["Cici"]).json()["invited"] == []   # for the author only
    assert refused(send(client, "POST", f"/{group}/invitations", code=client.code["Cici"]), "sudah")
    assert refused(send(client, "POST", f"/{group}/invitations", code="AAAAA-AAAAA"), "kode")
    sign_in(client, "user_cici")
    assert overview(client)["invitations"][0]["invited_by"] == "Budi"
    assert send(client, "DELETE", f"/{group}/members").json()["invitations"] == []
    sign_in(client)
    [waiting] = send(client, "POST", f"/{group}/invitations", code=client.code["Cici"]).json()["invited"]
    assert send(client, "DELETE", f"/{group}/members/{waiting['id']}").json()["invited"] == []


def test_friends_who_are_not_in_the_group_are_suggested(client, make):
    add(client, client.code["Budi"])
    group = make()
    assert client.get(f"/api/groups/{group}").json()["friends"] == []                # a request alone is not enough
    sign_in(client, "user_budi")
    add(client, client.code["Ana"])
    sign_in(client)
    assert client.get(f"/api/groups/{group}").json()["friends"] == [{"code": client.code["Budi"].replace("-", ""), "name": "Budi"}]
    assert send(client, "POST", f"/{group}/invitations", code=client.code["Budi"]).json()["friends"] == []


def test_shared_entry_is_read_by_members_and_a_follow_up_makes_a_copy(client, shared):
    [post] = posts(client, shared)
    assert (post["shared_by"], post["question"], post["mine"]) == ("Ana", "Berapa?", False)
    state = open_post(client, shared, post["id"])
    assert state["shared_by"] == "Ana" and state["results"] == client.state["results"]
    shown = str(state) + str(post) + client.get(f"/api/groups/{shared}").text + client.get("/api/groups").text
    assert "user_" not in shown and not any(code in shown for code in client.code.values())
    client.post("/api/ask", json={"language": "id", "question": "Lalu?"}, headers=SAFE)
    assert wait(client)["shared_by"] is None
    [copy] = past(client)["items"]
    assert copy["answers"] == 2 and copy["id"] != client.entry
    sign_in(client)
    [own] = past(client)["items"]
    assert (own["answers"], own["groups"], own["shares"]) == (1, 1, 0)
    # Opening one's own entry from the group is the same as opening it from the history.
    assert posts(client, shared)[0]["mine"] is True and open_post(client, shared, post["id"])["shared_by"] is None
    client.post("/api/ask", json={"language": "id", "question": "Lalu?"}, headers=SAFE)
    wait(client)
    assert [i["answers"] for i in past(client)["items"]] == [2]


def test_outsiders_see_nothing_and_cannot_share(client, shared):
    send(client, "DELETE", f"/{shared}/members")
    analyze(client, text="Punya Budi")
    own = past(client)["items"][0]["id"]
    assert posts(client, shared) == [] and open_post(client, shared, client.post_id)["error"]["code"] == "share_ended"
    assert refused(share(client, own, shared), "bukan anggotanya")
    send(client, "POST", f"/{shared}/members")
    share(client, client.entry, shared)                                             # Ana's entry, which Budi can only read
    assert len(posts(client, shared)) == 1 and share(client, own, shared).json() == [shared]
    share(client, own, shared)                                                      # twice changes nothing
    assert [p["shared_by"] for p in posts(client, shared)] == ["Budi", "Ana"]       # newest shared first


@pytest.mark.parametrize("ending", ["unshare", "entry", "group", "private", "removed", "left"])
def test_access_ends(client, shared, history, ending):
    # A member can neither take out someone else's entry nor manage the group.
    send(client, "DELETE", f"/{shared}/posts/{client.post_id}")
    share(client, client.entry, shared, "DELETE")
    for reply in (send(client, "DELETE", f"/{shared}"), send(client, "PUT", f"/{shared}", name="X", private=True),
                  send(client, "DELETE", f"/{shared}/members/{member(client, shared, 'Ana')}")):
        assert refused(reply, "Hanya pembuat")
    assert len(posts(client, shared)) == 1
    if ending == "left":
        assert send(client, "DELETE", f"/{shared}/members").json()["mine"] == []
    sign_in(client)
    if ending == "unshare":
        assert share(client, client.entry, shared, "DELETE").json() == []
    elif ending == "entry":
        client.delete(f"/api/history/{client.entry}", headers=SAFE)
    elif ending == "group":
        assert send(client, "DELETE", f"/{shared}").json()["mine"] == []
        assert history.database.query("SELECT group_id FROM group_members") == []
    elif ending in ("private", "removed"):
        assert send(client, "PUT", f"/{shared}", name="Baru", private=True).json()["name"] == "Baru"
        if ending == "removed":
            assert send(client, "DELETE", f"/{shared}/members/{member(client, shared, 'Budi')}").json()["members"] == 1
    if ending in ("unshare", "entry", "group"):
        assert history.database.query("SELECT * FROM group_posts") == []
    sign_in(client, "user_budi")
    if ending == "private":
        assert len(posts(client, shared)) == 1                                      # members stay
        return
    assert posts(client, shared) == [] and open_post(client, shared, client.post_id)["post"] is None
    if ending == "removed":
        assert client.post(f"/api/groups/{shared}/members", headers=SAFE).status_code == 422


def test_leaving_takes_ones_entries_along_and_the_author_can_moderate(client, shared):
    for text in ("satu", "dua"):
        analyze(client, text=text)
        share(client, past(client)["items"][0]["id"], shared)
    sign_in(client)
    newest = posts(client, shared)[0]["id"]
    send(client, "DELETE", f"/{shared}/posts/{newest}")
    assert [p["shared_by"] for p in posts(client, shared)] == ["Budi", "Ana"]
    assert refused(send(client, "DELETE", f"/{shared}/members"), "Hapus grupnya")
    send(client, "DELETE", f"/{shared}/members/{member(client, shared, 'Ana')}")    # the author cannot be removed
    send(client, "DELETE", f"/{shared}/members/{member(client, shared, 'Budi')}")
    assert [p["shared_by"] for p in posts(client, shared)] == ["Ana"]
    sign_in(client, "user_budi")
    send(client, "POST", f"/{shared}/members")                                      # public, so joining again works
    assert [p["shared_by"] for p in posts(client, shared)] == ["Ana"] and len(past(client)["items"]) == 2


def test_long_group_is_read_in_pages(client, shared, history):
    query = history.database.query
    row = query("SELECT * FROM analyses")[0]
    for n in range(25):
        query("INSERT INTO analyses VALUES (?, ?, 'text', NULL, ?, '', 1)", "user_ana", f"{n:013d}-{'a' * 16}", str(n))
        query("INSERT INTO group_posts VALUES (?, ?, 'user_ana', ?)", shared, f"{n:013d}-{'b' * 16}", f"{n:013d}-{'a' * 16}")
    first = client.get(f"/api/groups/{shared}/posts").json()
    rest = client.get(f"/api/groups/{shared}/posts", params={"after": first["next"]}).json()
    assert len(first["items"]) == 20 and len(rest["items"]) == 6 and rest["next"] is None
    assert rest["items"][-1]["question"] == row["question"]


def test_input_is_checked(client, make):
    for value in (" \n ", "x" * 61):
        assert refused(send(client, "POST", "", name=value), "Isi nama grup")
    assert send(client, "POST", "", name="A", private="yes").status_code == 400
    group = make()
    assert client.get("/api/groups/nope").status_code == 404
    assert client.post(f"/api/groups/{group}/members").status_code == 403            # not from the page
    sign_in(client, "user_dodi")                                                     # has no name yet
    assert overview(client) == {"named": False, "mine": [], "invitations": []}
    assert refused(send(client, "POST", "", name="A"), "Isi nama Anda")
    assert refused(send(client, "POST", f"/{group}/members"), "Isi nama Anda")


def test_groups_need_login_and_report_an_outage(client, history, monkeypatch):
    def fail(*_):
        raise DatabaseError("offline")

    monkeypatch.setattr(history.database, "query", fail)
    assert refused(client.get("/api/groups"), "Periksa koneksi")
    del client.headers["Authorization"]
    for method, path in (("GET", ""), ("POST", ""), ("GET", "/find"), ("GET", f"/{NO_GROUP}/posts"), ("POST", f"/{NO_GROUP}/members")):
        assert send(client, method, path).status_code == 401
