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

    def fingerprint(self):
        """Changes when the post changes, but not when its view count does."""
        stable = [self.caption, self.duration, self.created]
        return hashlib.sha256(json.dumps(stable).encode()).hexdigest()


@dataclass
class Assets:
    metadata: Metadata
    caption_method: str = "platform"
    video: Path | None = None
    timed_captions: Path | None = None
    other_media: int = 0           # further photos or videos in the post, not read
