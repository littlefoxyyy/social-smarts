"""Step 4: the evidence record that every model reads."""

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict

EXTRACTOR_VERSION = 2

Kind = Literal["caption", "speech", "ocr", "frame"]
Status = Literal["available", "sampled", "partial", "absent", "unavailable", "failed"]


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Source(Frozen):
    platform: str
    post_id: str
    url: str | None = None
    author: str | None = None
    duration_seconds: float | None = None
    captured_at: str
    # Unknown stays None. It must never become 0.
    view_count: int | None = None
    like_count: int | None = None
    comment_count: int | None = None


class Coverage(Frozen):
    status: Status
    method: str | None = None
    count: int | None = None
    largest_gap_s: float | None = None
    missing: tuple[tuple[float, float], ...] = ()


class Evidence(Frozen):
    id: str = ""
    kind: Kind
    text: str | None = None
    start_s: float | None = None
    end_s: float | None = None
    method: str
    unclear: bool = False
    image: str | None = None  # file name inside the record's private folder


class Record(Frozen):
    record_id: str
    owner: str
    source: Source
    coverage: dict[str, Coverage]
    evidence: tuple[Evidence, ...]
    video: str | None = None
    fingerprint: str
    extractor_version: int = EXTRACTOR_VERSION

    def find(self, evidence_id):
        return next((e for e in self.evidence if e.id == evidence_id), None)


def number(items):
    """Order evidence by caption, then time, then kind, and give it IDs."""
    order = {"caption": 0, "speech": 1, "ocr": 2, "frame": 3}
    items = sorted(
        items,
        key=lambda e: (e.kind != "caption", e.start_s or 0.0, order[e.kind]),
    )
    return tuple(
        item.model_copy(update={"id": f"E{i}"}) for i, item in enumerate(items, 1)
    )


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
