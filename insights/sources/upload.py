"""Step 2 for a video or text the user supplies."""

import hashlib
import shutil
from pathlib import Path

from ..errors import Blocked
from ..resolve import Post
from .base import Assets, Metadata

SUFFIXES = {".mp4", ".mov", ".webm", ".mkv", ".m4v"}


class Upload:
    def __init__(self, video=None, text=None):
        self.video = Path(video) if video else None
        self.text = (text or "").strip() or None
        if not self.video and not self.text:
            raise Blocked("nothing_supplied")
        if self.video and (not self.video.is_file() or self.video.suffix.lower() not in SUFFIXES):
            raise Blocked("bad_video")

    def post(self):
        digest = hashlib.sha256((self.text or "").encode())
        if self.video:
            with self.video.open("rb") as file:
                digest.update(hashlib.file_digest(file, "sha256").digest())
        return Post("upload", digest.hexdigest()[:24], None)

    def metadata(self, post):
        return Metadata(caption=self.text)

    def fetch(self, post, folder):
        copy = None
        if self.video:
            copy = folder / f"video{self.video.suffix.lower()}"
            shutil.copyfile(self.video, copy)
        return Assets(self.metadata(post), caption_method="supplied_by_user", video=copy)
