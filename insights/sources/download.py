"""Step 2 for public posts: one reader for every platform yt-dlp supports."""

import yt_dlp
from yt_dlp.utils import DownloadError

from ..errors import Blocked, Unreachable
from ..login import Silent
from .base import Assets, Metadata

MAX_BYTES = 1024 * 1024 * 1024
MAX_DURATION = 60 * 60
LONG = 10 * 60
VIDEO_TYPES = {".mp4", ".mov", ".webm", ".mkv", ".m4v"}
TEMPORARY = ("timed out", "timeout", "resolve", "connection", "network", "http error 5", "http error 429")


class Downloader:
    title_is_content = False   # True when the title says something the text does not
    checks_id = True           # False when the platform's own ID differs from the link's

    def __init__(self, login=None):
        self._login = login        # called only when a post cannot be read without one

    def metadata(self, post):
        def read(cookies):
            with self._open({}, cookies) as downloader:
                return self._metadata(self._look(downloader, post))

        return self._try(read)

    def fetch(self, post, folder):
        return self._try(lambda cookies: self._fetch(post, folder, cookies))

    def _try(self, work):
        """Without a login first. A connected login is used only when that fails."""
        try:
            return work(())
        except Blocked as error:
            cookies = self._login and error.code == "login_required" and self._login()
            if not cookies:
                raise
        try:
            return work(cookies)
        except Blocked as error:
            if error.code != "login_required":
                raise
            raise Blocked("post_blocked") from error     # signing in again would not help

    def _fetch(self, post, folder, cookies):
        options = {
            "outtmpl": {"default": str(folder / "video.%(ext)s")},
            "format": "bv*+ba/b",
            "merge_output_format": "mp4",
            "max_filesize": MAX_BYTES,
            "subtitlesformat": "vtt",
        }
        with self._open(options, cookies) as downloader:
            info = self._look(downloader, post)
            # Look before downloading: these would be thrown away afterwards.
            if info.get("live_status") in {"is_live", "is_upcoming"}:
                raise Blocked("live_video")
            if (info.get("duration") or 0) > MAX_DURATION:
                raise Blocked("too_long")
            media = list(info.get("entries") or []) if info.get("_type") == "playlist" else [info]
            video = next((m for m in media if m and m.get("formats")), None)
            if video:
                track = original_track(video)
                downloader.params.update(
                    writesubtitles=bool(track), subtitleslangs=[track] if track else [],
                    # H.264 first: every browser can play it back beside the report.
                    format_sort=["vcodec:h264", f"res:{720 if (video.get('duration') or 0) > LONG else 1080}", "acodec:aac"],
                )
                # Drop the choice made while looking. Otherwise its addresses get mixed into this one.
                video = downloader.sanitize_info(video, remove_private_keys=True)
                self._run(lambda: downloader.process_ie_result(video, download=True), "download_failed")
        files = [p for p in folder.glob("video.*") if p.suffix in VIDEO_TYPES]
        return Assets(
            metadata=self._metadata(info),
            video=next((p for p in files if p.stem == "video"), None),
            timed_captions=next(iter(folder.glob("video.*.vtt")), None),
            other_media=len(media) - 1,
        )

    def _open(self, options, cookies):
        downloader = yt_dlp.YoutubeDL({
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
            "noplaylist": True,
            "socket_timeout": 20,
            "retries": 2,
            "logger": Silent(),
            "ignore_no_formats_error": True,                  # text and photo posts still have words
            "allowed_extractors": ["default", "-generic"],    # never read an arbitrary page
        } | options)
        for cookie in cookies:
            downloader.cookiejar.set_cookie(cookie)
        return downloader

    def _look(self, downloader, post):
        info = self._run(lambda: downloader.extract_info(post.url, download=False))
        if not info:
            raise Blocked("login_required")
        found = {str(info.get("id")), str(info.get("display_id"))}
        if self.checks_id and post.post_id not in found:
            raise Blocked("login_required")  # some other page, such as a login page
        if not info.get("formats") and not info.get("entries") and not info.get("description"):
            raise Blocked("login_required")
        return info

    @staticmethod
    def _run(work, code="login_required"):
        try:
            return work()
        except DownloadError as error:
            message = str(error).lower()
            if any(word in message for word in TEMPORARY):
                raise Unreachable() from error
            raise Blocked(code) from error

    def _metadata(self, info):
        parts = [info.get("title") if self.title_is_content else None, info.get("description")]
        return Metadata(
            caption="\n\n".join(p for p in parts if p) or None,
            author=info.get("uploader") or info.get("channel"),
            duration=info.get("duration"),
            created=info.get("timestamp"),
            counts={k: info.get(k) for k in ("view_count", "like_count", "comment_count")},
        )


class YouTube(Downloader):
    title_is_content = True


class Facebook(Downloader):
    checks_id = False          # a post and the video inside it have different IDs


class Unreadable:
    """The platform is recognized, but shows post content only to its own apps."""

    def __init__(self, login=None):
        pass

    def metadata(self, post):
        raise Blocked("platform_unreadable")

    def fetch(self, post, folder):
        raise Blocked("platform_unreadable")


def original_track(info):
    """The caption track in the language that is spoken, or None when unsure.

    Several tracks can include translations. Automatic tracks are never listed here.
    """
    tracks = [name for name in info.get("subtitles") or {} if name != "live_chat"]
    if len(tracks) == 1:
        return tracks[0]
    spoken = info.get("language")
    return spoken if spoken in tracks else None

