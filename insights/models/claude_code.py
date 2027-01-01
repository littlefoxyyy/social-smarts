"""Claude, through the Claude Code program.

It uses the account the user is signed in to, or the API key this app was given for
hosting. A key found anywhere else is never used. Claude Code is normally an agent that
can run commands, so every call turns that off, and the call is stopped if anything is
still on.
"""

import base64
import io
import json
import os
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

from PIL import Image
from pydantic import ValidationError

from ..errors import ModelError
from .base import INSTRUCTIONS, BadFormat, Report, report_schema

LONG_EDGE = 1280
TIMEOUT_SECONDS = 300
# How Claude Code hands back a report that matches --json-schema. It does nothing else.
REPORT_TOOL = "StructuredOutput"
PROGRAM_PLACES = ("/opt/homebrew/bin/claude", "/usr/local/bin/claude", "~/.local/bin/claude")


def find_program():
    places = (Path(p).expanduser() for p in PROGRAM_PLACES)
    return shutil.which("claude") or next((str(p) for p in places if p.exists()), None)


class ClaudeCode:
    provider = "Claude Code"
    max_images = 20

    def __init__(self, name=None, program=None, api_key=None):
        self.name = name or os.environ.get("INSIGHTS_CLAUDE_MODEL", "claude-opus-5-6")
        self.program = program or find_program()
        self.api_key = api_key

    def command(self):
        return [
            self.program, "-p",
            "--model", self.name,
            "--effort", "medium",
            "--tools", "",                 # no built-in tools
            "--strict-mcp-config",         # no connected services
            "--safe-mode",                 # no hooks, skills, plugins or CLAUDE.md
            "--setting-sources", "",       # no personal or project settings
            "--disable-slash-commands",
            "--no-session-persistence",    # keep no copy of the conversation
            "--system-prompt", INSTRUCTIONS,
            "--json-schema", json.dumps(report_schema()),
            "--input-format", "stream-json",
            "--output-format", "stream-json",
            "--verbose",
        ]

    def analyze(self, request):
        if not self.program:
            raise ModelError("model_missing")
        content = [{"type": "text", "text": "<post>\n" + request.evidence_text() + "\n</post>"}]
        for evidence_id, path in request.images:
            content += [{"type": "text", "text": f"Image {evidence_id}:"}, _image(path)]
        content.append({"type": "text", "text": request.task_text()})
        message = {"type": "user", "message": {"role": "user", "content": content}}

        result, model = self._run(json.dumps(message) + "\n")
        if result is None:
            raise ModelError("model_failed", "Claude Code")
        if result.get("is_error"):
            problem = _problem(result)
            if self.api_key and problem.code == "model_sign_in":
                raise ModelError("model_failed", "401")      # visitors cannot fix the site's key
            raise problem
        if result.get("stop_reason") == "refusal":
            raise ModelError("model_refused")
        try:
            return Report.model_validate(result.get("structured_output")), model or self.name
        except ValidationError as error:
            raise BadFormat("the reply was not a complete report") from error

    def _run(self, message):
        """Returns (result event or None, name of the model that replied)."""
        with tempfile.TemporaryDirectory() as empty:
            try:
                process = subprocess.Popen(
                    self.command(), cwd=empty, env=_environment(self.api_key), text=True, encoding="utf-8",
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                )
            except OSError as error:
                raise ModelError("model_missing") from error
            timer = threading.Timer(TIMEOUT_SECONDS, process.kill)
            timer.start()
            result = model = None
            try:
                try:
                    process.stdin.write(message)
                    process.stdin.close()
                except BrokenPipeError:
                    pass                   # it stopped early; the output says why
                for line in process.stdout:
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    if event.get("type") == "system" and event.get("subtype") == "init":
                        _require_locked_down(event, self.api_key)
                    elif event.get("type") == "assistant":
                        model = event["message"].get("model") or model
                    elif event.get("type") == "result":
                        result = event
                process.wait()
            finally:
                timer.cancel()
                if process.poll() is None:
                    process.kill()
                process.wait()
                process.stdout.close()
        return result, model


def _environment(api_key=None):
    """Drop anything that would switch to another API key or provider."""
    kept = {
        k: v for k, v in os.environ.items()
        if not k.startswith(("ANTHROPIC_", "CLAUDE_CODE_")) and k != "CLAUDECODE"
    }
    return kept | ({"ANTHROPIC_API_KEY": api_key} if api_key else {})


def _require_locked_down(start, api_key=None):
    if set(start.get("tools", ["?"])) - {REPORT_TOOL} or start.get("mcp_servers"):
        raise ModelError("model_unsafe")
    if start.get("apiKeySource") != ("ANTHROPIC_API_KEY" if api_key else "none"):
        raise ModelError("model_billed")


def _problem(result):
    text = str(result.get("result") or "").lower()
    status = result.get("api_error_status")
    if status == 401 or "/login" in text or "logged in" in text:
        return ModelError("model_sign_in")
    if status == 429 or "limit" in text:
        return ModelError("model_limit")
    if status == 404 or "model" in text and "not" in text:
        return ModelError("model_unknown")
    return ModelError("model_failed", str(status or result.get("subtype") or "Claude Code"))


def _image(path):
    with Image.open(path) as image:
        image.thumbnail((LONG_EDGE, LONG_EDGE))
        buffer = io.BytesIO()
        image.convert("RGB").save(buffer, "JPEG", quality=85)
    data = base64.standard_b64encode(buffer.getvalue()).decode()
    return {
        "type": "image",
        "source": {"type": "base64", "media_type": "image/jpeg", "data": data},
    }
