"""What every source returns."""

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Metadata:
    caption: str | None = None
    author: str | None = None
    duration: float | None = None
    created: int | None = None
    counts: dict = field(default_factory=dict)
    photos: int = 0

    def fingerprint(self):
        """Changes when the post changes, but not when its view count does."""
        stable = [self.caption, self.duration, self.created, self.photos]
        return hashlib.sha256(json.dumps(stable).encode()).hexdigest()


@dataclass
class Assets:
    metadata: Metadata
    caption_method: str = "platform"
    video: Path | None = None
    timed_captions: Path | None = None
    photos: list = field(default_factory=list)   # (position in the post, file)
    photos_failed: int = 0
    other_media: int = 0           # further photos or videos in the post, not read
