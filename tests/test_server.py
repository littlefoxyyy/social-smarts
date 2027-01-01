"""The web server, through real HTTP requests to the app."""

import threading
import time
from types import SimpleNamespace

import pytest
from starlette.testclient import TestClient

from conftest import LINK, FakeAccounts, FakeClerk, FakeModel, FakeSource, report, stored
from insights.errors import Blocked, InsightsError, ModelError, Unreachable
from server import create_app

SAFE = {"X-Insights": "1"}


def sign_in(client, user="user_ana"):
    client.headers["Authorization"] = f"Bearer {user}"
    assert client.post("/api/sign-in", headers=SAFE).status_code == 200


@pytest.fixture
def start(store, history):
    opened = []

    def build(*replies, **options):
        model = FakeModel(*(replies or [report()]))
        client = TestClient(create_app(FakeClerk(), history, store, FakeAccounts(model), **options), base_url="http://localhost")
        client.__enter__()
        opened.append(client)
        assert client.get("/").status_code == 200
        sign_in(client)
        client.model = model
        return client

    yield build
    for client in opened:
        client.__exit__(None, None, None)


def wait(client):
    for _ in range(200):
        state = client.get("/api/session").json()
        if not state["step"]:
            return state
        time.sleep(0.02)
    raise AssertionError("still working")


def analyze(client, **data):
    reply = client.post("/api/analyze", json={"language": "id"} | data, headers=SAFE)
    assert reply.status_code == 202, reply.text
    return wait(client)


def test_text_to_report_follow_up_export_and_delete(start, store):
    client = start()
    state = analyze(client, text="Promo Rp300.000", question="Berapa?")
    assert state["results"][0]["question"] == "Berapa?" and state["post"]["evidence"][0]["text"] == "Promo Rp300.000"
    client.post("/api/ask", json={"language": "en", "question": "And?"}, headers=SAFE)
    assert [r["question"] for r in wait(client)["results"]] == ["Berapa?", "And?"]
    assert "# Laporan postingan" in client.get("/export/0.md").text
    assert client.get("/export/1.json").json()["question"] == "And?"
    assert client.get("/export/9.md").status_code == 404
    assert client.delete("/api/post", headers=SAFE).json()["post"] is None
    assert list(store.root.iterdir()) == []


def test_model_failure_keeps_evidence_and_can_be_retried(start):
    client = start(ModelError("model_limit"), report())
    state = analyze(client, text="Halo")
    assert state["error"]["code"] == "model_limit" and state["post"] and not state["results"]
    client.post("/api/ask", json={"language": "id", "question": ""}, headers=SAFE)
    state = wait(client)
    assert state["error"] is None and len(state["results"]) == 1


def test_link_problems_and_saved_copy(start, monkeypatch):
    source = FakeSource()
    monkeypatch.setattr("insights.workflow.SOURCES", {"tiktok": source})
    client = start()
    assert analyze(client, link="https://www.tiktok.com/@maker")["error"]["code"] == "not_a_post"
    assert analyze(client, link=LINK)["post"]["source"]["url"] == LINK
    source.error = Unreachable()
    state = analyze(client, link=LINK)
    assert state["error"]["saved"] and state["post"] is None
    client.post("/api/use-saved", headers=SAFE)
    assert wait(client)["results"]
    source.error = Blocked("post_blocked")
    calls = len(client.model.requests)
    assert analyze(client, link=LINK)["error"]["code"] == "post_blocked"
    assert len(client.model.requests) == calls


def test_other_sites_and_other_sessions_get_nothing(start, store):
    client = start()
    analyze(client, text="Rahasia")
    assert client.post("/api/analyze", json={"language": "id", "text": "x"}).status_code == 403
    assert client.delete("/api/post").status_code == 403
    assert client.get("/api/session", headers={"Host": "evil.example"}).status_code == 400
    client.cookies.clear()
    assert client.get("/api/session").status_code == 401
    assert client.get("/media/E1").status_code == 401
    sign_in(client)
    assert client.get("/api/session").json()["post"] is None


def test_bad_requests_are_refused(start, monkeypatch):
    client = start()
    for data in ("nope", {"language": "xx"}, {"language": "id", "text": 5}, {"language": "id", "question": "x" * 2001}):
        assert client.post("/api/analyze", json=data, headers=SAFE).status_code == 400
    assert client.post("/api/upload?type=exe", content=b"x", headers=SAFE).status_code == 415
    monkeypatch.setattr("server.MAX_UPLOAD", 4)
    assert client.post("/api/upload?type=mp4", content=b"12345", headers=SAFE).status_code == 413
    assert client.get("/static/../server.py").status_code == 404
    assert "default-src 'self'" in client.get("/").headers["content-security-policy"]


def test_closed_page_is_cleaned_up(start, store):
    client = start(idle_seconds=0.2)
    analyze(client, text="Halo")
    time.sleep(0.8)
    assert list(store.root.iterdir()) == []


def test_stopping_the_app_deletes_its_material(store, history):
    with TestClient(create_app(FakeClerk(), history, store, FakeAccounts(FakeModel(report()))), base_url="http://localhost") as client:
        sign_in(client)
        analyze(client, text="Halo")
        assert list(store.root.iterdir())
    assert list(store.root.iterdir()) == []


@pytest.mark.media
def test_uploaded_video_plays_back_with_seeking(start, tmp_path):
    from conftest import make_clip

    client = start()
    clip = make_clip(tmp_path, "up", [(3, "Promo Rp50.000")])
    assert client.post("/api/upload?type=mp4", content=clip.read_bytes(), headers=SAFE).status_code == 204
    state = analyze(client, video=True, text="Caption")
    frame = next(e["id"] for e in state["post"]["evidence"] if e["kind"] == "frame")
    assert client.get(f"/media/{frame}").headers["content-type"] == "image/jpeg"
    part = client.get("/media/video", headers={"Range": "bytes=0-99"})
    assert part.status_code == 206 and len(part.content) == 100


def test_logins_are_connected_used_and_forgotten(start, monkeypatch):
    used, read = [], []

    def make(login):
        used.append(login())
        return FakeSource(error=None if used[-1] else Blocked("login_required"))

    def read_logins(browser, platforms):
        read.append((browser, platforms))
        if platforms == ["facebook"]:
            raise Blocked("login_not_found", "Firefox")
        return {"tiktok": ["secret-cookie"]}

    monkeypatch.setattr("insights.workflow.SOURCES", {"tiktok": make})
    monkeypatch.setattr("server.installed", lambda: {"firefox": "Firefox"})
    monkeypatch.setattr("server.read_logins", read_logins)
    client = start()

    def connect(headers=SAFE, **data):
        return client.post("/api/logins", json={"language": "id", "browser": "firefox"} | data, headers=headers)

    assert analyze(client, link=LINK)["error"]["code"] == "login_required"
    assert connect(headers={}).status_code == 403                    # another website cannot do this
    assert connect(browser="/etc").status_code == connect(platform="threads").status_code == 400
    assert read == []
    assert "Firefox" in connect(platform="facebook").json()["error"]["id"]
    reply = connect()
    assert reply.json()["logins"] == {"tiktok": "firefox"} and "secret" not in reply.text
    assert analyze(client, link=LINK)["results"]
    assert client.delete("/api/logins/tiktok", headers=SAFE).json()["logins"] == {}
    assert analyze(client, link=LINK)["error"]["code"] == "login_required"
    assert used == [None, ["secret-cookie"], None]

    other = TestClient(client.app, base_url="http://localhost")       # someone else's page
    connect()
    sign_in(other, "user_budi")
    assert other.get("/api/session").json()["logins"] == {}


class FakeWindow:
    saved, platform = (), None

    def __init__(self):
        self.closed = threading.Event()

    def available(self): return True
    def cookies(self, platform): return ["cookie"] if platform in self.saved else None
    def forget(self, platform): self.saved = ()
    def forget_all(self): self.saved = ()
    def wait(self): self.closed.wait(5)

    def open(self, platform):
        self.closed.clear()
        self.platform = platform

    def close(self):
        self.platform = None
        self.closed.set()


def test_sign_in_window(start, monkeypatch):
    monkeypatch.setattr("insights.workflow.SOURCES", {
        "tiktok": lambda login: FakeSource(error=None if login() else Blocked("login_required"))})
    window = FakeWindow()
    client = start(window=window)
    begin = lambda platform="tiktok", headers=SAFE: client.post(
        "/api/window", json={"language": "id", "platform": platform}, headers=headers)
    assert begin(headers={}).status_code == 403 and begin("threads").status_code == 400
    assert begin().json()["window"] == "tiktok"
    state = client.delete("/api/window", headers=SAFE).json()
    assert state["window"] is None and state["window_error"]           # closed without signing in
    begin()
    assert client.delete("/api/window?cancel=1", headers=SAFE).json()["window_error"] is None
    begin()
    window.saved = ("tiktok",)
    state = client.delete("/api/window", headers=SAFE).json()
    assert state["logins"] == {"tiktok": "window"} and state["window_error"] is None
    assert analyze(client, link=LINK)["results"]
    assert client.delete("/api/logins/tiktok", headers=SAFE).json()["logins"] == {}


# Login and history


def test_nothing_works_without_login(start):
    client = start()
    analyze(client, text="Rahasia")
    del client.headers["Authorization"]
    for method, path in [
        ("GET", "/api/session"), ("GET", "/api/history"), ("POST", "/api/sign-in"), ("POST", "/api/analyze"),
        ("POST", "/api/ask"), ("POST", "/api/upload?type=mp4"), ("POST", "/api/use-saved"), ("POST", "/api/save"),
        ("DELETE", "/api/post"), ("POST", "/api/logins"), ("DELETE", "/api/logins/all"), ("POST", "/api/window"),
        ("DELETE", "/api/window"), ("POST", f"/api/history/{'1' * 13}-{'a' * 16}/open"),
        ("DELETE", f"/api/history/{'1' * 13}-{'a' * 16}"),
    ]:
        assert client.request(method, path, headers=SAFE).status_code == 401, path
        assert client.request(method, path, headers=SAFE | {"Authorization": "Bearer nonsense"}).status_code == 401, path
    # Another user's valid token does not open this browser's session either.
    assert client.get("/api/session", headers={"Authorization": "Bearer user_budi"}).status_code == 401


def test_signing_out_and_switching_user_leave_nothing_behind(start, store):
    client = start()
    analyze(client, text="Rahasia")
    sign_in(client)                                                   # reloading the page keeps the work
    assert client.get("/api/session").json()["post"]
    assert client.delete("/api/sign-in").status_code == 403
    assert client.delete("/api/sign-in", headers=SAFE).status_code == 204
    assert client.get("/export/0.md").status_code == 401 and list(store.root.iterdir()) == []
    sign_in(client)
    analyze(client, text="Rahasia")
    sign_in(client, "user_budi")
    assert client.get("/api/session").json()["post"] is None and list(store.root.iterdir()) == []


def past(client, **query):
    return client.get("/api/history", params=query).json()


def open_past(client, entry_id):
    assert client.post(f"/api/history/{entry_id}/open", headers=SAFE).status_code == 202
    return wait(client)


def test_history_is_kept_reopened_and_continued(start, store):
    client = start()
    before = analyze(client, text="Promo Rp300.000", question="Berapa?")
    client.delete("/api/sign-in", headers=SAFE)
    assert list(store.root.iterdir()) == []                           # only the copy in R2 is left
    sign_in(client)
    [item] = past(client)["items"]
    assert (item["question"], item["preview"], item["answers"]) == ("Berapa?", "ok", 1)
    after = open_past(client, item["id"])
    assert after["results"] == before["results"] and after["post"]["evidence"] == before["post"]["evidence"]
    client.post("/api/ask", json={"language": "en", "question": "And?"}, headers=SAFE)
    assert len(wait(client)["results"]) == 2
    [item] = past(client)["items"]                                    # the same entry, not a second one
    assert item["answers"] == 2 and len(open_past(client, item["id"])["results"]) == 2


def test_history_belongs_to_one_user(start, history):
    client = start()
    analyze(client, text="Rahasia")
    [item] = past(client)["items"]
    sign_in(client, "user_budi")
    assert past(client)["items"] == []
    state = open_past(client, item["id"])
    assert state["error"]["code"] == "history_unavailable" and state["post"] is None
    client.delete(f"/api/history/{item['id']}", headers=SAFE)
    sign_in(client)
    assert len(past(client)["items"]) == 1
    assert client.post("/api/history/..%2Fuser_budi/open", headers=SAFE).status_code == 404


def test_deleting_removes_every_object(start, history):
    client = start()
    analyze(client, text="Satu")
    assert client.delete("/api/post", headers=SAFE).json()["post"] is None and stored(history) == []
    analyze(client, text="Dua")
    [item] = past(client)["items"]
    assert client.delete(f"/api/history/{item['id']}", headers=SAFE).json()["post"] is None
    assert stored(history) == []


def test_history_pages_are_newest_first(start, monkeypatch):
    monkeypatch.setattr("insights.history.PAGE", 2)
    client = start()
    for text in ("a", "b", "c"):
        analyze(client, text=text, question=text)
    first = past(client)
    second = past(client, after=first["next"])
    assert [i["question"] for i in first["items"] + second["items"]] == ["c", "b", "a"] and second["next"] is None


@pytest.mark.parametrize("part", ["client", "database"])
def test_failed_save_keeps_the_answer_and_can_be_repeated(start, history, monkeypatch, part):
    client = start()
    real, failing = getattr(history, part), [True]

    def broken(*values, **options):
        if failing and (part == "client" or values[0].startswith("INSERT")):
            raise OSError("offline")
        return real.put_object(**options) if part == "client" else real.query(*values)

    monkeypatch.setattr(history, part, SimpleNamespace(put_object=broken, query=broken))
    state = analyze(client, text="Halo")
    assert state["error"]["code"] == "history_not_saved" and len(state["results"]) == 1
    assert past(client)["items"] == []
    failing.clear()
    calls = len(client.model.requests)
    client.post("/api/save", headers=SAFE)
    assert wait(client)["error"] is None and len(past(client)["items"]) == 1
    assert len(client.model.requests) == calls                        # saving again asks the model nothing


def test_failed_delete_is_reported(start, history, monkeypatch):
    client = start()
    analyze(client, text="Halo")

    def fail(*_):
        raise InsightsError("history_not_deleted")

    monkeypatch.setattr(history, "delete", fail)
    state = client.delete("/api/post", headers=SAFE).json()
    assert state["error"]["code"] == "history_not_deleted" and state["post"]


@pytest.mark.media
def test_video_and_frames_come_back_from_history(start, tmp_path):
    from conftest import make_clip

    client = start()
    clip = make_clip(tmp_path, "kept", [(3, "Promo Rp50.000")])
    client.post("/api/upload?type=mp4", content=clip.read_bytes(), headers=SAFE)
    analyze(client, video=True)
    client.delete("/api/sign-in", headers=SAFE)
    sign_in(client)
    state = open_past(client, past(client)["items"][0]["id"])
    frame = next(e["id"] for e in state["post"]["evidence"] if e["kind"] == "frame")
    assert client.get("/media/video").content == clip.read_bytes()
    assert client.get(f"/media/{frame}").headers["content-type"] == "image/jpeg"


def test_hosted_site_answers_to_its_own_name_with_a_secure_cookie(store, history):
    app = create_app(FakeClerk(), history, store, FakeAccounts(FakeModel(report())), host="insights.example.com")
    with TestClient(app, base_url="https://insights.example.com") as client:
        client.headers["Authorization"] = "Bearer user_ana"
        cookie = client.post("/api/sign-in", headers=SAFE).headers["set-cookie"].lower()
        assert "secure" in cookie and "httponly" in cookie
        assert analyze(client, text="Halo")["results"]
        assert client.get("/", headers={"Host": "other.example"}).status_code == 400


def test_only_a_few_jobs_run_at_once(store, history):
    from server import MAX_JOBS

    running, most, gate, lock = 0, 0, threading.Event(), threading.Lock()

    def slow(request):
        nonlocal running, most
        with lock:
            running += 1
            most = max(most, running)
        gate.wait(5)
        with lock:
            running -= 1
        return report()

    with TestClient(create_app(FakeClerk(), history, store, FakeAccounts(FakeModel(slow))), base_url="http://localhost") as client:
        people = []
        for number in range(MAX_JOBS + 2):
            client.cookies.clear()
            sign_in(client, f"user_{number}")
            people.append((f"Bearer user_{number}", client.cookies["insights_session"]))
            assert client.post("/api/analyze", json={"language": "id", "text": "Halo"}, headers=SAFE).status_code == 202
        time.sleep(0.5)
        assert running == MAX_JOBS
        gate.set()
        for token, cookie in people:
            client.cookies.clear()
            client.cookies.set("insights_session", cookie)
            client.headers["Authorization"] = token
            assert wait(client)["results"]
    assert most == MAX_JOBS


def test_hosted_wording_never_says_the_visitors_computer(monkeypatch):
    from insights import text

    monkeypatch.setattr(text, "TEXT", dict(text.TEXT))
    text.describe_as_hosted()
    assert not [k for k, pair in text.TEXT.items() if "komputer ini" in pair[0] or "this computer" in pair[1]]
    assert "server" in text.t("local_ocr", "id")
