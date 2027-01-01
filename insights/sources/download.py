"""Step 2 for public posts: one reader for every platform yt-dlp supports."""

import contextlib
import html
import io
import re

import yt_dlp
from PIL import Image, ImageOps
from yt_dlp.networking import Request
from yt_dlp.networking.exceptions import RequestError
from yt_dlp.utils import DownloadError, YoutubeDLError

from ..errors import Blocked, Unreachable
from ..login import Silent
from .base import Assets, Metadata

MAX_BYTES = 1024 * 1024 * 1024
MAX_DURATION = 60 * 60
LONG = 10 * 60
MAX_PHOTOS = 35                # the most TikTok allows; other platforms allow fewer
MAX_PHOTO_BYTES = 30 * 1024 * 1024
PHOTO_EDGE = 2048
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
            several = info.get("_type") == "playlist"
            media = list(info.get("entries") or []) if several else [info]
            videos = [m for m in media if m and m.get("formats")]
            video = next(iter(videos), None)
            found = info["photos"]
            total = max(len(media) if several else 0, len(videos) + len(found))
            photos = _save_photos(downloader, found[:MAX_PHOTOS], post.url, folder)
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
            photos=photos,
            photos_failed=min(len(found), MAX_PHOTOS) - len(photos),
            other_media=max(0, total - bool(video) - min(len(found), MAX_PHOTOS)),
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

    def _read(self, downloader, post):
        """The platform's answer. Platforms with photos add their addresses as info["photos"]."""
        return self._run(lambda: downloader.extract_info(post.url, download=False))

    def _look(self, downloader, post):
        info = self._read(downloader, post)
        if not info:
            raise Blocked("login_required")
        # For every photo, in the order of the post: addresses to try, best first.
        info.setdefault("photos", [])
        found = {str(info.get("id")), str(info.get("display_id"))}
        if self.checks_id and post.post_id not in found:
            raise Blocked("login_required")  # some other page, such as a login page
        if not info.get("formats") and not info.get("entries") and not info.get("description") and not info["photos"]:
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
            photos=len(info["photos"]),
        )


class YouTube(Downloader):
    title_is_content = True


class Instagram(Downloader):
    def _read(self, downloader, post):
        info = super()._read(downloader, post)
        if info:
            media = [info]
            if info.get("_type") == "playlist":
                media = info["entries"] = list(info.get("entries") or [])
            info["photos"] = [
                [t["url"] for t in reversed(m["thumbnails"])]        # the best one is last
                for m in media if m and not m.get("formats") and m.get("thumbnails")
            ]
        return info


class X(Downloader):
    """yt-dlp leaves photos out, so they are taken from the same answer it reads."""

    def _read(self, downloader, post):
        seen = _overhear(downloader, "Twitter", "_extract_status", self._without_links)
        info = super()._read(downloader, post)
        if info and seen:
            media = (seen[-1].get("extended_entities") or {}).get("media") or []
            addresses = [m.get("media_url_https") for m in media if m.get("type") == "photo"]
            info["photos"] = [[f"{a}?name=large", a] for a in addresses if a]
        return info

    @staticmethod
    def _without_links(status):
        """Otherwise yt-dlp leaves a post without video for the first page it links to."""
        if isinstance(status.get("entities"), dict):
            status["entities"]["urls"] = []


class TikTok(Downloader):
    """A photo post looks like a video with only music, so its photos are read from the same answer."""

    def _read(self, downloader, post):
        seen = _overhear(downloader, "TikTok", "_extract_web_data_and_status")
        info = super()._read(downloader, post)
        detail = seen[-1][0] if info and seen else None
        images = ((detail or {}).get("imagePost") or {}).get("images") or []
        photos = [(i.get("imageURL") or {}).get("urlList") or [] for i in images]
        if any(photos):
            info.update(photos=photos, formats=[], duration=None, subtitles={})
        return info


class LinkedIn(Downloader):
    """yt-dlp reads only posts with a video. Photos are taken from the page it opened."""

    PHOTOS = re.compile(r"<ul[^>]*\bfeed-images-content\b.*?</ul>", re.DOTALL)
    ADDRESS = re.compile(r'<img[^>]*?\b(?:data-delayed-url|src)="(https://media\.licdn\.com/[^"]+)"')

    def _read(self, downloader, post):
        seen = _overhear(downloader, "LinkedIn", "_download_webpage")
        try:
            return super()._read(downloader, post)
        except Blocked:
            page = seen[-1] if seen and isinstance(seen[-1], str) else ""
            place = self.PHOTOS.search(page)             # the first is the post; comments come later
            photos = [[html.unescape(a)] for a in self.ADDRESS.findall(place[0])] if place else []
            if not photos:
                raise
            reader = downloader.get_info_extractor("LinkedIn")
            author = next((j["author"].get("name") for j in reader._yield_json_ld(page, post.post_id, fatal=False)
                           if isinstance(j, dict) and isinstance(j.get("author"), dict)), None)
            return {"id": post.post_id, "description": reader._og_search_description(page, default=None),
                    "uploader": author, "photos": photos}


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


def _overhear(downloader, reader, method, change=None):
    """Keep what one step of a yt-dlp reader returns. Empty when yt-dlp no longer has that step."""
    seen = []
    reader = downloader.get_info_extractor(reader)
    real = getattr(reader, method, None)

    def listen(*arguments, **options):
        answer = real(*arguments, **options)
        if change:
            with contextlib.suppress(AttributeError, TypeError):
                change(answer)
        seen.append(answer)
        return answer

    if real:
        setattr(reader, method, listen)
    return seen


def _save_photos(downloader, photos, page, folder):
    """Save every photo as a JPEG. Returns [(position, file)] without those that failed."""
    saved = []
    for position, addresses in enumerate(photos, 1):
        path = folder / f"photo-{position:02d}.jpg"
        for address in addresses[:3]:
            if not address.startswith("https://"):
                continue
            try:
                with contextlib.closing(downloader.urlopen(Request(address, headers={"Referer": page}))) as reply:
                    data = reply.read(MAX_PHOTO_BYTES + 1)
                if len(data) > MAX_PHOTO_BYTES:
                    continue
                with Image.open(io.BytesIO(data), formats=("JPEG", "PNG", "WEBP", "GIF")) as image:
                    image = ImageOps.exif_transpose(image).convert("RGB")
                    image.thumbnail((PHOTO_EDGE, PHOTO_EDGE))
                    image.save(path, "JPEG", quality=90)
            except (RequestError, YoutubeDLError, OSError, ValueError, SyntaxError, Image.DecompressionBombError):
                path.unlink(missing_ok=True)
                continue
            saved.append((position, path))
            break
    return saved


def original_track(info):
    """The caption track in the language that is spoken, or None when unsure.

    Several tracks can include translations. Automatic tracks are never listed here.
    """
    tracks = [name for name in info.get("subtitles") or {} if name != "live_chat"]
    if len(tracks) == 1:
        return tracks[0]
    spoken = info.get("language")
    return spoken if spoken in tracks else None

