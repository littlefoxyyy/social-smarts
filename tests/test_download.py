"""The shared reader, with a stand-in for the platform's answer. No platform is contacted."""

import functools
import http.server
import sqlite3
import subprocess
import threading

import pytest
import yt_dlp

from conftest import make_clip
from insights.errors import Blocked, Unreachable
from insights.extract.all import extract
from insights.extract.media import probe
from insights import login
from insights.resolve import Post
from insights.sources.download import Downloader, YouTube, original_track

POST = Post("youtube", "abc", "https://www.youtube.com/watch?v=abc")


@pytest.fixture
def platform(monkeypatch):
    """Set platform.info to a dict or an exception."""
    class Platform:
        info = None

    def extract_info(self, url, download=True, **options):
        assert not download, "details must be checked before anything is downloaded"
        if isinstance(Platform.info, Exception):
            raise Platform.info
        info = {"extractor": "test", "extractor_key": "Test", "webpage_url": url} | Platform.info
        if info.get("formats"):
            return self.process_ie_result(info, download=False)
        return info

    monkeypatch.setattr(yt_dlp.YoutubeDL, "extract_info", extract_info)
    return Platform


def test_text_post_without_video(platform, tmp_path):
    platform.info = {"id": "abc", "title": "x", "description": "just words", "uploader": "jack"}
    assets = Downloader().fetch(POST, tmp_path)
    items, coverage, _ = extract(assets, tmp_path)
    assert [(e.kind, e.text) for e in items] == [("caption", "just words")]
    assert coverage["visuals"].status == coverage["speech"].status == "unavailable"


@pytest.mark.parametrize("info, code", [
    ({"id": "other", "description": "Log in"}, "login_required"),
    ({"id": "abc", "description": ""}, "login_required"),
    ({"id": "abc", "description": "x", "live_status": "is_live"}, "live_video"),
    ({"id": "abc", "description": "x", "duration": 3601}, "too_long"),
    (yt_dlp.utils.DownloadError("Private video. Sign in"), "login_required"),
])
def test_unusable_posts_stop_before_any_download(platform, tmp_path, info, code):
    platform.info = info
    with pytest.raises(Blocked) as caught:
        Downloader().fetch(POST, tmp_path)
    assert caught.value.code == code and list(tmp_path.iterdir()) == []


def test_network_trouble_can_be_retried(platform, tmp_path):
    platform.info = yt_dlp.utils.DownloadError("The read operation timed out")
    with pytest.raises(Unreachable):
        Downloader().fetch(POST, tmp_path)


def test_youtube_title_is_part_of_the_words(platform):
    platform.info = {"id": "abc", "title": "How to save", "description": "Links below"}
    assert YouTube().metadata(POST).caption == "How to save\n\nLinks below"
    assert Downloader().metadata(POST).caption == "Links below"


def test_translated_captions_are_not_used():
    assert original_track({"subtitles": {"id": []}}) == "id"
    assert original_track({"subtitles": {"id": [], "en": []}, "language": "id"}) == "id"
    assert original_track({"subtitles": {"id": [], "en": []}}) is None
    assert original_track({"subtitles": {"live_chat": []}}) is None


def test_the_chosen_version_is_downloaded_from_its_own_address(platform, tmp_path):
    """Looking picks picture + sound; downloading then picks one complete H.264 file."""
    asked = []

    class Files(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            self.send_response(200 if self.path == "/whole.mp4" and not Files.refuse else 403)
            self.send_header("Content-Length", "4")
            self.end_headers()
            self.wfile.write(b"clip")

        def log_message(self, *a): ...

    Files.refuse = False
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Files)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    platform.info = {"id": "abc", "title": "x", "description": "words", "duration": 4, "formats": [
        {"format_id": "sound", "url": f"{base}/sound.m4a", "ext": "m4a", "vcodec": "none", "acodec": "mp4a"},
        {"format_id": "whole", "url": f"{base}/whole.mp4", "ext": "mp4"},
        {"format_id": "picture", "url": f"{base}/picture.mp4", "ext": "mp4", "vcodec": "vp09", "acodec": "none", "height": 1920, "width": 1080},
    ]}
    try:
        assert Downloader().fetch(POST, tmp_path).video.read_bytes() == b"clip"
        assert asked == ["/whole.mp4"]
        Files.refuse = True
        (tmp_path / "again").mkdir()
        with pytest.raises(Blocked) as caught:
            Downloader(lambda: pytest.fail("a login would not help")).fetch(POST, tmp_path / "again")
        assert caught.value.code == "download_failed"
    finally:
        server.shutdown()


@pytest.mark.media
def test_separate_picture_sound_and_captions_become_one_video(platform, tmp_path):
    served, folder = tmp_path / "served", tmp_path / "record"
    served.mkdir(), folder.mkdir()
    clip = make_clip(served, "clip", [(4, "Halo")], "Selamat pagi semua")
    for name, options in {"v.mp4": ["-an"], "a.m4a": ["-vn"]}.items():
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(clip), *options, "-c", "copy", str(served / name)], check=True)
    (served / "id.vtt").write_text("WEBVTT\n\n00:01.000 --> 00:02.000\nSelamat pagi semua\n")
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=served)
    handler.func.log_message = lambda *a: None
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    entry = {
        "id": "one", "title": "x", "duration": 4, "language": "id",
        "extractor": "test", "extractor_key": "Test", "webpage_url": base,
        "subtitles": {"id": [{"url": f"{base}/id.vtt", "ext": "vtt"}], "en": [{"url": f"{base}/none.vtt", "ext": "vtt"}]},
        "formats": [
            {"format_id": "v", "url": f"{base}/v.mp4", "ext": "mp4", "vcodec": "avc1", "acodec": "none", "height": 1280, "width": 720},
            {"format_id": "a", "url": f"{base}/a.m4a", "ext": "m4a", "vcodec": "none", "acodec": "mp4a"},
        ],
    }
    platform.info = {"_type": "playlist", "id": "abc", "description": "Album", "entries": [{"id": "photo", "formats": []}, entry, entry]}
    try:
        assets = Downloader().fetch(POST, folder)
    finally:
        server.shutdown()
    assert probe(assets.video)[1:] == (True, True)
    assert "Selamat pagi" in assets.timed_captions.read_text()
    assert assets.metadata.caption == "Album" and assets.other_media == 2


@pytest.fixture
def browser(monkeypatch, tmp_path):
    """A made-up Firefox profile, read by the real code. The user's own browsers are never opened."""
    profile = tmp_path / "profile"
    profile.mkdir()
    real = login.extract_cookies_from_browser

    def fill(*cookies):
        with sqlite3.connect(profile / "cookies.sqlite") as database:
            database.execute("CREATE TABLE moz_cookies (host, name, value, path, expiry, isSecure, originAttributes)")
            database.executemany("INSERT INTO moz_cookies VALUES (?, ?, ?, '/', 4102444800, 1, '')", cookies)
        database.close()

    monkeypatch.setattr(login, "extract_cookies_from_browser",
                        lambda name, _, logger: real("firefox", profile=str(profile), logger=logger))
    return fill


def test_only_the_chosen_platforms_login_is_used(platform, browser, monkeypatch):
    browser((".youtube.com", "SID", "secret"), (".bank.example", "session", "private"), (".notyoutube.com", "SID", "x"))
    platform.info = {"id": "abc", "description": "members only"}
    found = login.read_logins("firefox", ["youtube", "facebook"])
    assert {k: [(c.domain, c.value) for c in v] for k, v in found.items()} == {"youtube": [(".youtube.com", "secret")]}
    asked = []

    def give():
        asked.append(1)
        return found["youtube"]

    source = Downloader(give)
    assert source.metadata(POST).caption == "members only" and not asked     # not needed, so not used

    seen = []

    def private(self, url, **options):
        seen.append([c.value for c in self.cookiejar])
        return {"id": "abc", "description": "private words"} if seen[-1] else None

    monkeypatch.setattr(yt_dlp.YoutubeDL, "extract_info", private)
    assert source.metadata(POST).caption == "private words" and seen == [[], ["secret"]]
    monkeypatch.setattr(yt_dlp.YoutubeDL, "extract_info", lambda *a, **k: None)
    with pytest.raises(Blocked) as caught:
        source.metadata(POST)
    assert caught.value.code == "post_blocked"       # signing in again would not help


def test_missing_login_is_explained(browser):
    browser((".youtube.com", "VISITOR", "not signed in"))
    with pytest.raises(Blocked) as caught:
        login.read_logins("firefox", ["youtube"])
    assert (caught.value.code, caught.value.detail) == ("login_not_found", "Firefox")


def test_browser_that_cannot_be_read_is_explained(browser):
    with pytest.raises(Blocked) as caught:           # no database was made
        login.read_logins("chrome", ["youtube"])
    assert (caught.value.code, caught.value.detail) == ("login_not_found", "Chrome")


def test_no_browser_is_opened_unless_chosen(platform, monkeypatch):
    monkeypatch.setattr(login, "extract_cookies_from_browser", lambda *a, **k: pytest.fail("opened a browser"))
    platform.info = {"id": "abc", "description": "public"}
    assert Downloader().metadata(POST).caption == "public"
