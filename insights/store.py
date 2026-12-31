"""Private storage: one randomly named folder per record."""

import os
import secrets
import shutil
import time
from pathlib import Path

from pydantic import ValidationError

from .record import EXTRACTOR_VERSION, Record

MAX_AGE_SECONDS = 24 * 60 * 60
DEFAULT_ROOT = Path(__file__).resolve().parent.parent / "data"


class Store:
    def __init__(self, root=None, max_age=MAX_AGE_SECONDS):
        self.root = Path(root or os.environ.get("INSIGHTS_DATA_DIR") or DEFAULT_ROOT)
        self.max_age = max_age
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.cleanup()

    def new_folder(self):
        folder = self.root / f"rec-{secrets.token_hex(16)}"
        folder.mkdir(mode=0o700)
        return folder

    def folder(self, record):
        return self.root / record.record_id

    def save(self, record):
        path = self.folder(record) / "record.json"
        temporary = path.with_suffix(".tmp")
        temporary.write_text(record.model_dump_json(indent=2), encoding="utf-8")
        temporary.replace(path)
        return record

    def exists(self, record):
        path = self.folder(record) / "record.json"
        return path.exists() and not self._expired(self.folder(record))

    def find(self, owner, platform, post_id):
        """Newest usable record for exactly this owner and post."""
        found = [
            r
            for r in self._records()
            if (r.owner, r.source.platform, r.source.post_id, r.extractor_version)
            == (owner, platform, post_id, EXTRACTOR_VERSION)
        ]
        return max(found, key=lambda r: r.source.captured_at, default=None)

    def delete(self, record):
        shutil.rmtree(self.folder(record), ignore_errors=True)

    def delete_owner(self, owner):
        for record in list(self._records()):
            if record.owner == owner:
                self.delete(record)

    def cleanup(self):
        for folder in self.root.glob("rec-*"):
            if self._expired(folder):
                shutil.rmtree(folder, ignore_errors=True)

    def _expired(self, folder):
        # record.json is written once, so its time is the record's age.
        try:
            marker = folder / "record.json"
            started = (marker if marker.exists() else folder).stat().st_mtime
        except OSError:
            return True
        return time.time() - started > self.max_age

    def _records(self):
        for path in self.root.glob("rec-*/record.json"):
            if self._expired(path.parent):
                continue
            try:
                yield Record.model_validate_json(path.read_text(encoding="utf-8"))
            except (OSError, ValidationError):
                continue
