"""Each user's finished analyses. The table in Cloudflare D1 is what the history page
shows. The files are in a private Cloudflare R2 bucket:

users/<user>/posts/<id>/entry.json     the evidence record and every answer
users/<user>/posts/<id>/files/<name>   the video and its frames

The row is written last and deleted first, so half an entry is never shown.
"""

import contextlib
import json
import re
import secrets
import shutil
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import fields
from datetime import datetime, timezone

import boto3
from boto3.exceptions import Boto3Error
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from .errors import InsightsError
from .friends import READABLE, TABLES
from .groups import READABLE as READABLE_IN_GROUP
from .groups import TABLES as GROUP_TABLES
from .labels import TABLES as LABEL_TABLES
from .models.base import Report
from .record import Record
from .workflow import Result

ID = re.compile(r"\d{13}-[0-9a-f]{16}")
NEWEST_FIRST = 10**13                 # IDs start with a time that counts down, so they sort newest first
PAGE = 20
PREVIEW = 200
TABLE = """
CREATE TABLE IF NOT EXISTS analyses (
    user_id  TEXT NOT NULL,
    id       TEXT NOT NULL,
    platform TEXT NOT NULL,
    author   TEXT,
    question TEXT NOT NULL,
    preview  TEXT NOT NULL,
    answers  INTEGER NOT NULL,
    PRIMARY KEY (user_id, id)
) WITHOUT ROWID"""


class History:
    def __init__(self, account_id, access_key_id, secret_access_key, bucket, database):
        self.bucket, self.database = bucket, database
        self.client = boto3.client(
            "s3", endpoint_url=f"https://{account_id}.r2.cloudflarestorage.com", region_name="auto",
            aws_access_key_id=access_key_id, aws_secret_access_key=secret_access_key,
            config=Config(
                connect_timeout=10, read_timeout=60, retries={"mode": "standard", "max_attempts": 3},
                request_checksum_calculation="when_required", response_checksum_validation="when_required",
            ),
        )

    def prepare(self):
        """Check that both services answer, and create the tables the first time."""
        with _problems("history_unavailable"):
            self.client.list_objects_v2(Bucket=self.bucket, MaxKeys=1)
            for statement in (TABLE, *TABLES, *LABEL_TABLES, *GROUP_TABLES):
                self.database.query(statement)

    @staticmethod
    def new_id():
        return f"{NEWEST_FIRST - time.time_ns() // 1_000_000:013d}-{secrets.token_hex(8)}"

    def save(self, user, entry_id, record, folder, results, link):
        """Add an entry, or replace the answers of one that is already there."""
        post = _post(user, entry_id)
        first = results[0]
        with _problems("history_not_saved"):
            if not self.database.query("SELECT 1 FROM analyses WHERE user_id = ? AND id = ?", user, entry_id):
                _all(lambda name: self.client.upload_file(str(folder / name), self.bucket, f"{post}files/{name}"),
                     _files(record))
            self._write(f"{post}entry.json", {
                "link": link,
                "record": record.model_dump(mode="json", exclude={"owner", "record_id"}),
                "results": [_pack(result) for result in results],
            })
            self.database.query(
                "INSERT INTO analyses (user_id, id, platform, author, question, preview, answers) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT (user_id, id) DO UPDATE SET answers = excluded.answers",
                user, entry_id, record.source.platform, record.source.author,
                first.question, first.report.answer.text[:PREVIEW], len(results))

    def list(self, user, after=None, label=""):
        """One page of entries, newest first, and the ID to continue after. May be limited to one label."""
        with _problems("history_unavailable"):
            items, more = _page(self.database.query(
                "SELECT id, platform, author, question, preview, answers, "
                "(SELECT COUNT(*) FROM shares WHERE owner_id = user_id AND entry_id = id) AS shares, "
                "(SELECT COUNT(*) FROM group_posts g WHERE g.owner_id = analyses.user_id AND g.entry_id = analyses.id) AS groups, "
                "(SELECT json_group_array(label) FROM entry_labels l WHERE l.user_id = analyses.user_id AND l.entry_id = id) AS labels "
                "FROM analyses WHERE user_id = ? AND id > ? AND (? = '' OR EXISTS ("
                "SELECT 1 FROM entry_labels l WHERE l.user_id = analyses.user_id AND l.label = ? AND l.entry_id = id)) "
                "ORDER BY id LIMIT ?", user, after or "", label, label, PAGE + 1))
            return [{**item, "labels": sorted(json.loads(item["labels"]), key=str.lower)} for item in items], more

    def shared(self, user, after=None):
        """Like list, but the entries friends share with this user."""
        with _problems("history_unavailable"):
            return _page(self.database.query(
                "SELECT a.id, a.platform, a.author, a.question, a.preview, a.answers, p.name AS shared_by "
                f"{READABLE} AND s.entry_id > ? ORDER BY s.entry_id LIMIT ?", user, after or "", PAGE + 1))

    def in_group(self, user, after=None, group=""):
        """Like shared, but the entries in one of the user's groups. IDs and times are those of sharing."""
        with _problems("history_unavailable"):
            items, more = _page(self.database.query(
                "SELECT s.id, a.platform, a.author, a.question, a.preview, a.answers, p.name AS shared_by, "
                "s.owner_id = reader.user_id AS mine "
                f"{READABLE_IN_GROUP} AND s.id > ? ORDER BY s.id LIMIT ?", user, group, after or "", PAGE + 1))
            return [{**item, "mine": bool(item["mine"])} for item in items], more

    def open(self, user, entry_id, owner, store):
        """Copy an entry back to this computer. Returns its record, results and link."""
        post = _post(user, entry_id)
        folder = store.new_folder()
        try:
            with _problems("history_unavailable"):
                entry = self._read(f"{post}entry.json")
                record = Record.model_validate({**entry["record"], "record_id": folder.name, "owner": owner})
                results = [_unpack(result, record) for result in entry["results"]]
                _all(lambda name: self.client.download_file(self.bucket, f"{post}files/{name}", str(folder / name)),
                     _files(record))
            store.save(record)
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        return record, results, entry["link"]

    def delete(self, user, entry_id):
        with _problems("history_not_deleted"):
            self.database.query("DELETE FROM analyses WHERE user_id = ? AND id = ?", user, entry_id)
            self.database.query("DELETE FROM shares WHERE owner_id = ? AND entry_id = ?", user, entry_id)
            self.database.query("DELETE FROM group_posts WHERE owner_id = ? AND entry_id = ?", user, entry_id)
            self.database.query("DELETE FROM entry_labels WHERE user_id = ? AND entry_id = ?", user, entry_id)
            pages = self.client.get_paginator("list_objects_v2").paginate(
                Bucket=self.bucket, Prefix=_post(user, entry_id))
            _all(self._remove, [item["Key"] for page in pages for item in page.get("Contents", [])])

    # Objects

    def _read(self, key):
        return json.loads(self.client.get_object(Bucket=self.bucket, Key=key)["Body"].read())

    def _write(self, key, data):
        self.client.put_object(Bucket=self.bucket, Key=key, ContentType="application/json",
                               Body=json.dumps(data, ensure_ascii=False).encode())

    def _remove(self, key):
        self.client.delete_object(Bucket=self.bucket, Key=key)


@contextlib.contextmanager
def _problems(code):
    try:
        yield
    except (BotoCoreError, ClientError, Boto3Error, OSError, ValueError, KeyError, TypeError) as error:
        raise InsightsError(code) from error


def _page(rows):
    items = [{**row, "created_at": _created(row["id"])} for row in rows[:PAGE]]
    return items, items[-1]["id"] if len(rows) > PAGE else None


def _created(entry_id):
    made = datetime.fromtimestamp((NEWEST_FIRST - int(entry_id[:13])) / 1000, timezone.utc)
    return made.isoformat(timespec="seconds")


def _post(user, entry_id):
    return f"users/{user}/posts/{entry_id}/"


def _files(record):
    names = [item.image for item in record.evidence if item.image]
    return list(dict.fromkeys([*names, record.video] if record.video else names))


def _all(work, items):
    with ThreadPoolExecutor(8) as pool:
        return list(pool.map(work, items))


def _pack(result):
    values = {f.name: getattr(result, f.name) for f in fields(result) if f.name not in ("record", "report")}
    return {**values, "report": result.report.model_dump()}


def _unpack(values, record):
    return Result(**{**values, "record": record, "report": Report.model_validate(values["report"])})
