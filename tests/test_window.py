"""The sign-in window with the real Firefox, hidden, against a made-up platform."""

import dataclasses
import http.server
import threading
import time

import pytest

from insights import platforms
from insights.login import application, installed
from insights.window import LoginWindow

needs_firefox = pytest.mark.skipif(not application("firefox"), reason="Firefox is not installed")


@pytest.fixture
def site(monkeypatch):
    """A sign-in page on this computer. site.ready decides when the login succeeds."""
    class Page(http.server.BaseHTTPRequestHandler):
        ready = threading.Event()
        visits = 0

        def do_GET(self):
            Page.visits += self.path == "/login"
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Set-Cookie", "visitor=1; Max-Age=9999")
            if Page.ready.is_set():
                self.send_header("Set-Cookie", "sessionid=secret; Max-Age=9999; HttpOnly")
            self.end_headers()
            self.wfile.write(b"<script>setTimeout(() => location.reload(), 500)</script>Sign in")

        def log_message(self, *arguments): ...

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setitem(platforms.PLATFORMS, "tiktok", dataclasses.replace(
        platforms.PLATFORMS["tiktok"], login_domain="localhost",
        login_page=f"http://localhost:{server.server_port}/login"))
    yield Page
    server.shutdown()


def until(check, seconds=30):
    deadline = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < deadline, "took too long"
        time.sleep(0.2)


@needs_firefox
@pytest.mark.media
def test_window_closes_itself_and_the_login_lasts(site, tmp_path):
    folder = tmp_path / "login"
    window = LoginWindow(folder, ["-headless"])
    window.open("tiktok")
    process = window._process
    waiting = threading.Thread(target=window.wait)
    waiting.start()
    until(lambda: site.visits > 2)
    assert process.poll() is None and window.platform == "tiktok" and window.saved == ()
    site.ready.set()
    waiting.join(40)
    assert process.poll() is not None and window.platform is None
    assert folder.stat().st_mode & 0o077 == 0

    later = LoginWindow(folder)                          # the app was started again
    assert later.saved == ("tiktok",) and later.cookies("youtube") is None
    assert {c.name: c.value for c in later.cookies("tiktok")}["sessionid"] == "secret"
    later.forget("tiktok")
    assert later.saved == () and later.cookies("tiktok") is None
    assert LoginWindow(folder).saved == ()
    later.forget_all()
    assert not folder.exists()


@needs_firefox
@pytest.mark.media
def test_window_can_be_closed_early(site, tmp_path):
    window = LoginWindow(tmp_path / "login", ["-headless"])
    window.open("tiktok")
    process = window._process
    until(lambda: site.visits)
    window.close()
    assert process.poll() is not None and window.saved == () and window.platform is None


def test_a_deleted_browser_is_not_offered(monkeypatch, tmp_path):
    from insights import login
    (tmp_path / "data").mkdir()
    monkeypatch.setattr(login, "BROWSERS", {"chrome": ("Chrome", tmp_path / "data", "No Such Browser.app")})
    assert installed() == {}
