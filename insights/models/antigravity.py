"""Gemini, through Google's own Antigravity program (agy), with one login per user.

Every user signs in with their own Google account. Each gets a separate home folder, so
agy keeps their logins apart, and nobody uses another user's login or quota. This app
runs the unmodified program and never reads the login it stores, as Google's terms ask.

agy is an agent that can open files and run commands, and it has no switch that turns
that off. So commands, writing, browsing and the folders with secrets are denied, and a
run is stopped as soon as it opens anything but the frames of the post.
"""

import contextlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from PIL import Image
from pydantic import ValidationError

from ..errors import ModelError
from ..login import SUPPORT
from ..store import DEFAULT_ROOT
from .base import INSTRUCTIONS, BadFormat, Report, report_schema

FOLDER = SUPPORT / "Social Media Insights" / "Antigravity"
APP = Path(__file__).resolve().parents[2]
PROGRAM_PLACES = ("~/.local/bin/agy", "/opt/homebrew/bin/agy", "/usr/local/bin/agy")
USER = re.compile(r"user_[A-Za-z0-9]+")           # also a folder name
SIGN_IN_PAGE = re.compile(r"https://accounts\.google\.com/\S+")
MODEL = re.compile(r"([a-z0-9][a-z0-9.-]*)\t(.+)")
MAX_IMAGES = 20
LONG_EDGE = 1280
TIMEOUT_SECONDS = 600
COMMAND_SECONDS = 60
SIGN_IN_SECONDS = 10 * 60
MODE = "request-review"                           # denies what nobody is there to approve
DENIED = ("command(*)", "write_file(*)", "mcp(*)", "read_url(*)", "execute_url(*)", "download_url(*)")
KEPT = ("HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "SSL_CERT_FILE", "LANG", "TMPDIR")
# What agy keeps of a conversation. Deleted after every report.
TRACES = ("conversations", "brain", "annotations", "implicit", "log", "scratch", "presence", "history.jsonl",
          "conversation_summaries.db", "conversation_summaries.db-shm", "conversation_summaries.db-wal",
          "jetbox_summaries_proto.pb", "cli.log")


def find_program():
    places = (Path(p).expanduser() for p in PROGRAM_PLACES)
    return shutil.which("agy") or next((str(p) for p in places if p.exists()), None)


class Antigravity:
    """Every user's Antigravity account on this server."""

    def __init__(self, root=None, program=None):
        self.root = Path(root or os.environ.get("INSIGHTS_ANTIGRAVITY_DIR") or FOLDER).resolve()
        self.program = program or find_program()
        places = (self.root, APP, os.environ.get("INSIGHTS_DATA_DIR") or DEFAULT_ROOT, Path.home(), "/proc", "/etc")
        self.denied = [*DENIED, *(f"read_file({Path(p).resolve()})" for p in places)]
        self._accounts = {}
        self._lock = threading.Lock()

    def account(self, user):
        if not USER.fullmatch(user):
            raise ValueError("not a user ID")
        with self._lock:
            return self._accounts.setdefault(user, Account(self, user))

    def close(self):
        for account in list(self._accounts.values()):
            account.cancel_sign_in()


class Account:
    """One user's login, the models it may use, and the one they chose."""

    def __init__(self, server, user):
        self.server = server
        self.folder = server.root / user
        self.home = self.folder / "home"
        self.checked = False
        self.email = None
        self.models = {}                          # ID -> name
        self.limits = None                        # None until agy has been asked
        self.sign_in_page = None
        self._signing_in = None
        self._lock = threading.RLock()            # agy runs once at a time for each user

    def state(self):
        """What the page shows. Never starts a program."""
        return {
            "checked": self.checked, "signed_in": bool(self.email), "email": self.email,
            "sign_in_page": self.sign_in_page, "model": self.chosen(),
            "models": [{"id": key, "name": name} for key, name in self.models.items()], "limits": self.limits,
        }

    def refresh(self):
        """Ask agy who is signed in and which models this account may use."""
        if not self._lock.acquire(blocking=not self.checked):
            return                                # writing a report; what is known is recent
        try:
            email, models = None, {}
            if self.home.is_dir():
                code, output = self._run("login", "--status")
                found = re.search(r"Signed in as (\S+)", output)
                if code == 0:
                    email = found[1] if found else "Google"
                elif "not signed in" not in output.lower():
                    raise ModelError("agy_failed", "login --status")
            if email:
                code, output = self._run("models")
                models = {m[1]: m[2].strip() for m in map(MODEL.fullmatch, output.splitlines()) if m}
                if code or not models:
                    raise _problem(output)
            if email != self.email:
                self.limits = None
            self.email, self.models, self.checked = email, models, True
        finally:
            self._lock.release()

    def refresh_limits(self):
        """Ask agy how much of every usage limit is left. Which limits exist depends on the plan."""
        if not self.email or not self._lock.acquire(blocking=self.limits is None):
            return                                # signed out, or writing a report; the page asks again after it
        try:
            code, output = self._run("usage", "--json")
            if code:
                raise _problem(output)
            self.limits = _limits(output)
        finally:
            self._lock.release()

    # Signing in. Google's page shows a code, which the user brings back here.

    def start_sign_in(self):
        if not self.server.program:
            raise ModelError("agy_missing")
        with self._lock:
            self.cancel_sign_in()
            self._prepare_home()
            process = self._signing_in = self._open("login", "--no-browser", stderr=subprocess.STDOUT)
            timer = threading.Timer(COMMAND_SECONDS, _stop, [process])
            timer.start()
            try:
                for line in process.stdout:
                    if found := SIGN_IN_PAGE.search(line):
                        self.sign_in_page = found[0]
                        break
            finally:
                timer.cancel()
            if not self.sign_in_page:
                self.cancel_sign_in()
                raise ModelError("agy_failed", "login")
            process.limit = threading.Timer(SIGN_IN_SECONDS, self._expire, [process])
            process.limit.daemon = True
            process.limit.start()

    def finish_sign_in(self, code):
        code = code.strip()
        if not code or not code.isprintable() or " " in code:
            raise ModelError("agy_code")
        with self._lock:
            process = self._signing_in
            if not process or process.poll() is not None:
                self.cancel_sign_in()
                raise ModelError("agy_code")
            try:
                process.communicate(code + "\n", timeout=COMMAND_SECONDS)
            except (subprocess.TimeoutExpired, OSError) as error:
                raise ModelError("agy_failed", "login") from error
            finally:
                accepted = process.poll() == 0
                self.cancel_sign_in()
            if not accepted:
                raise ModelError("agy_code")
            self.refresh()
            if not self.email:
                raise ModelError("agy_failed", "login")

    def cancel_sign_in(self):
        process, self._signing_in, self.sign_in_page = self._signing_in, None, None
        if process:
            if limit := getattr(process, "limit", None):
                limit.cancel()
            _stop(process)
            for pipe in (process.stdin, process.stdout):
                with contextlib.suppress(OSError, ValueError):
                    pipe.close()

    def _expire(self, process):
        if process is self._signing_in:
            self.cancel_sign_in()

    def sign_out(self):
        with self._lock:
            self.cancel_sign_in()
            if self.home.is_dir():
                with contextlib.suppress(ModelError):
                    self._run("logout")
            shutil.rmtree(self.folder, ignore_errors=True)
            self.email, self.models, self.limits, self.checked = None, {}, None, True

    # Models

    def chosen(self):
        """The user's choice, or the first model when they made none or may no longer use it."""
        with contextlib.suppress(OSError):
            saved = (self.folder / "model").read_text()
            if saved in self.models:
                return saved
        return next(iter(self.models), None)

    def choose(self, model):
        if model not in self.models:
            raise ModelError("agy_model")
        (self.folder / "model").write_text(model)

    def model(self):
        """The chosen model, ready to write a report."""
        if not self.server.program:
            raise ModelError("agy_missing")
        if not self.checked:
            self.refresh()
        if not self.email:
            raise ModelError("agy_sign_in")
        chosen = self.chosen()
        return Gemini(self, chosen, self.models[chosen])

    # Running agy

    def _prepare_home(self):
        self.home.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.folder.chmod(0o700)
        keychain = self._keychain()
        if sys.platform != "darwin" or keychain.exists():
            return
        # Without a keychain of its own, macOS would ask on screen for a missing one.
        keychain.parent.mkdir(parents=True, exist_ok=True)
        (self.home / "Library" / "Preferences").mkdir(exist_ok=True)
        for arguments in (["create-keychain", "-p", "", keychain], ["set-keychain-settings", keychain],
                          ["list-keychains", "-d", "user", "-s", keychain], ["default-keychain", "-d", "user", "-s", keychain]):
            self._security(*arguments)

    def _keychain(self):
        return self.home / "Library" / "Keychains" / "login.keychain-db"

    def _security(self, *arguments):
        try:
            done = subprocess.run(["/usr/bin/security", *map(str, arguments)], env=self._environment(),
                                  stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
        except (OSError, subprocess.TimeoutExpired) as error:
            raise ModelError("agy_failed", "keychain") from error
        if done.returncode:
            raise ModelError("agy_failed", "keychain")

    def _environment(self):
        """Nothing else is passed on, so agy cannot find this app's keys or another way to pay."""
        kept = {name: os.environ[name] for name in KEPT if name in os.environ}
        return kept | {"HOME": str(self.home), "PATH": "/usr/local/bin:/usr/bin:/bin"}

    def _open(self, *arguments, cwd=None, stderr=subprocess.DEVNULL):
        if not self.server.program:
            raise ModelError("agy_missing")
        if self._keychain().exists():
            self._security("unlock-keychain", "-p", "", self._keychain())       # locked after a restart
        try:
            return subprocess.Popen(
                [self.server.program, *arguments], cwd=cwd or self.home, env=self._environment(), text=True,
                encoding="utf-8", errors="replace", stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=stderr,
                start_new_session=True,
            )
        except OSError as error:
            raise ModelError("agy_missing") from error

    def _run(self, *arguments):
        process = self._open(*arguments, stderr=subprocess.STDOUT)
        try:
            output, _ = process.communicate(timeout=COMMAND_SECONDS)
        except subprocess.TimeoutExpired as error:
            raise ModelError("agy_failed", arguments[0]) from error
        finally:
            _stop(process)
        return process.returncode, output

    def _forget_conversations(self):
        kept = self.home / ".gemini" / "antigravity-cli"
        for name in TRACES:
            path = kept / name
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path, ignore_errors=True)
            else:
                with contextlib.suppress(OSError):
                    path.unlink(missing_ok=True)


class Gemini:
    """One model of one user's account."""

    provider = "Antigravity"
    max_images = MAX_IMAGES

    def __init__(self, account, key, name):
        self.account, self.key, self.name = account, key, name

    def command(self):
        settings = {"permissions": {"allow": [], "deny": self.account.server.denied}, "toolPermission": MODE}
        return [
            "-p=",                                # the prompt comes through stdin, out of the process list
            "--model", self.key,
            "--settings", json.dumps(settings),
            "--disable-slash-commands",
            "--print-timeout", f"{TIMEOUT_SECONDS}s",
            "--json-schema", json.dumps(report_schema()),
            "--input-format", "stream-json",
            "--output-format", "stream-json",
        ]

    def analyze(self, request):
        with tempfile.TemporaryDirectory(prefix="insights-frames-") as folder:
            folder = Path(folder).resolve()
            frames = {}
            for evidence_id, path in request.images:
                frames[folder / f"{evidence_id}.jpg"] = evidence_id
                _shrink(path, folder / f"{evidence_id}.jpg")
            prompt = "\n\n".join(filter(None, [
                INSTRUCTIONS, _viewing(frames),
                "<post>\n" + request.evidence_text() + "\n</post>", request.task_text(),
            ]))
            message = json.dumps({"event": "user", "message": {"content": prompt}}) + "\n"
            with self.account._lock:
                try:
                    result, opened = self._run(message, folder, frames)
                finally:
                    self.account._forget_conversations()
        if result is None:
            raise ModelError("agy_failed", "agy")
        if result.get("status") != "SUCCESS":
            problem = _problem(str(result.get("error")))
            if problem.code == "agy_sign_in":
                self.account.email, self.account.models, self.account.limits = None, {}, None
            raise problem
        if unseen := [name for path, name in frames.items() if path not in opened]:
            raise BadFormat("these images were not opened with read_file first: " + ", ".join(unseen))
        try:
            return Report.model_validate(result.get("structured_output")), self.name
        except ValidationError as error:
            raise BadFormat("the reply was not a complete report") from error

    def _run(self, message, folder, frames):
        """Returns (result event or None, the frames it opened)."""
        process = self.account._open(*self.command(), cwd=folder)
        timer = threading.Timer(TIMEOUT_SECONDS + 10, _stop, [process])
        timer.start()
        result, opened = None, set()
        try:
            with contextlib.suppress(BrokenPipeError):    # it stopped early; the output says why
                process.stdin.write(message)
                process.stdin.close()
            for line in process.stdout:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                kind = event.get("event")
                if kind == "init" and event["init"].get("permission_mode") != MODE:
                    raise ModelError("agy_unsafe")
                if kind == "step_update" and event["step_update"].get("step_type") == "tool":
                    step = event["step_update"]
                    path = _opened_file(step, folder)
                    if path not in frames:
                        raise ModelError("agy_unsafe")
                    if step.get("state") == "DONE":
                        opened.add(path)
                elif kind == "result":
                    result = event["result"]
        finally:
            timer.cancel()
            _stop(process)
            process.stdout.close()
        return result, opened


def _viewing(frames):
    if not frames:
        return "Use no tools. There are no images to view."
    listed = "\n".join(f"- {name}: {path}" for path, name in frames.items())
    return ("Before you write, view every image below with read_file, all in one parallel batch. "
            f"Open no other file and use no other tool.\n{listed}")


def _opened_file(step, folder):
    """The file this step opens, or None when it does anything else."""
    path = ((step.get("tool_info") or {}).get("parameters") or {}).get("Path")
    if step.get("tool_name") != "read_file" or not isinstance(path, str):
        return None
    return (folder / path.removeprefix("file://")).resolve()


def _limits(output):
    """Every limit agy reports, such as weekly or five hours, whatever it is called."""
    try:
        reply = next(json.loads(line) for line in output.splitlines() if line.startswith("{"))
        return [{
            "group": str(group.get("name") or ""), "name": str(bucket.get("name") or ""),
            "window": str(bucket.get("window") or "").lower(), "resets": bucket.get("reset_time"),
            "left": bucket.get("remaining_fraction"),       # None when agy does not say
        } for group in reply["command"]["data"].get("groups") or [] for bucket in group.get("buckets") or []]
    except (StopIteration, ValueError, KeyError, TypeError, AttributeError) as error:
        raise ModelError("agy_failed", "usage") from error


def _problem(text):
    text = text.lower()
    if "authentication" in text or "sign in" in text or "signed in" in text:
        return ModelError("agy_sign_in")
    if any(word in text for word in ("quota", "exhausted", "rate limit", "429")):
        return ModelError("agy_limit")
    if "model" in text and ("not recognized" in text or "invalid model" in text):
        return ModelError("agy_model")
    return ModelError("agy_failed", "agy")


def _stop(process):
    """End agy and everything it started."""
    if process.poll() is None:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(process.pid, signal.SIGKILL)
    process.wait()


def _shrink(source, target):
    with Image.open(source) as image:
        image.thumbnail((LONG_EDGE, LONG_EDGE))
        image.convert("RGB").save(target, "JPEG", quality=85)
