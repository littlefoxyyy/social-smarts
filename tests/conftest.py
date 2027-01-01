import os
import shutil
import sqlite3
import subprocess
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

os.environ["MOTO_S3_CUSTOM_ENDPOINTS"] = "https://account.r2.cloudflarestorage.com"   # read when moto is imported
from moto import mock_aws

from insights.history import History
from insights.models.base import Answer, Report
from insights.sources.base import Assets, Metadata
from insights.store import Store

LINK = "https://www.tiktok.com/@maker/video/7000000000000000001"


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "data")


class FakeD1:
    """D1 is SQLite, so the real statements run here in memory. test_database.py checks the web API."""

    def __init__(self):
        self.connection = sqlite3.connect(":memory:", check_same_thread=False, isolation_level=None)
        self.connection.row_factory = sqlite3.Row

    def query(self, sql, *values):
        return [dict(row) for row in self.connection.execute(sql, values).fetchall()]


@pytest.fixture
def history():
    """The real R2 client, talking to a bucket in memory."""
    with mock_aws():
        history = History("account", "key", "secret", "bucket", FakeD1())
        history.client.create_bucket(Bucket="bucket", CreateBucketConfiguration={"LocationConstraint": "auto"})
        history.prepare()
        yield history


def stored(history):
    """Everything kept for any user: files in R2 and rows in D1."""
    rows = history.database.query("SELECT * FROM analyses")
    return rows + [item["Key"] for item in history.client.list_objects_v2(Bucket="bucket").get("Contents", [])]


class FakeClerk:
    """Accepts the user's ID as the token. test_account.py checks real tokens."""

    publishable_key, domain, scripts = "pk_test_x", "clerk.example", []

    def user(self, token):
        return token if token.startswith("user_") else None


@pytest.fixture(autouse=True)
def own_login_folder(tmp_path, monkeypatch):
    """Tests must never touch the logins saved on this computer."""
    monkeypatch.setenv("INSIGHTS_LOGIN_DIR", str(tmp_path / "login"))


def report(status="answered", evidence=("E1",), **lists):
    empty = dict(observations=[], interpretations=[], recommendations=[], conflicts=[], unanswered=[])
    return Report(answer=Answer(status=status, text="ok", evidence=list(evidence)), **(empty | lists))


class FakeModel:
    """Stands in for the provider. Replies are reports, exceptions or functions."""

    provider, name, max_images = "Fake", "fake-1", 20

    def __init__(self, *replies):
        self.replies, self.requests = list(replies), []

    def analyze(self, request):
        self.requests.append((request.evidence_text(), request.task_text(), list(request.images)))
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, Exception):
            raise reply
        return (reply(request) if callable(reply) else reply), self.name


class FakeAccounts:
    """Everyone is signed in to Gemini and gets the same model. test_antigravity.py checks real accounts."""

    def __init__(self, model):
        self._model = model

    def account(self, user):
        return self

    def model(self):
        return self._model

    def state(self):
        return {"signed_in": True}

    def close(self):
        pass


class FakeSource:
    """Stands in for TikTok and counts every request made to it."""

    def __init__(self, caption="Send your flight number.", video=None, error=None):
        self.caption, self.video, self.error, self.calls = caption, video, error, []

    def __call__(self, login=None):
        return self

    def metadata(self, post):
        self.calls.append("metadata")
        if self.error:
            raise self.error
        return Metadata(caption=self.caption, author="maker", counts={"like_count": None})

    def fetch(self, post, folder):
        self.calls.append("fetch")
        if self.error:
            raise self.error
        video = shutil.copy(self.video, folder / "video.mp4") if self.video else None
        return Assets(Metadata(caption=self.caption, author="maker", counts={"like_count": None}),
                      video=Path(video) if video else None)


def make_clip(folder, name, screens, words=None, voice="Damayanti"):
    """Build a real clip. screens is [(seconds, text)]; words are spoken after 1 s."""
    inputs, parts = [], []
    for index, (seconds, text) in enumerate(screens):
        image = Image.new("RGB", (720, 1280), ["#204060", "#f4e8d0", "#305030"][index % 3])
        ImageDraw.Draw(image).multiline_text(
            (60, 500), text, fill="black" if index % 3 == 1 else "white",
            font=ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 52), spacing=16)
        path = folder / f"{name}-{index}.png"
        image.save(path)
        inputs += ["-loop", "1", "-t", str(seconds), "-r", "25", "-i", str(path)]
        parts.append(f"[{index}:v]")
    total = sum(s for s, _ in screens)
    graph = f"{''.join(parts)}concat=n={len(screens)}:v=1:a=0[v]"
    audio = []
    if words:
        speech = folder / f"{name}.aiff"
        subprocess.run(["say", "-v", voice, "-o", str(speech), words], check=True)
        inputs += ["-i", str(speech)]
        graph += f";[{len(screens)}:a]adelay=1000:all=1,apad[a]"
        audio = ["-map", "[a]", "-c:a", "aac"]
    clip = folder / f"{name}.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex", graph, "-map", "[v]",
                    *audio, "-t", str(total), "-pix_fmt", "yuv420p", str(clip)], check=True)
    return clip
