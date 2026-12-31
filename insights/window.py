"""A separate Firefox window for signing in, with its own profile.

The user signs in on the platform's own page. This app never sees the password and
does not control the window. It only checks whether the platform's login cookie has
arrived. The profile stays on this computer, readable only by this user, until deleted.
"""

import contextlib
import os
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import time
from pathlib import Path

from .errors import Blocked
from .login import SUPPORT, application, belongs, read_logins
from .platforms import PLATFORMS

FOLDER = SUPPORT / "Social Media Insights" / "Login"   # outside Documents, which iCloud may copy
TIME_LIMIT = 15 * 60
SETTINGS = {
    "signon.rememberSignons": False,                    # never offer to store passwords here
    "browser.shell.checkDefaultBrowser": False,
    "browser.aboutwelcome.enabled": False,
    "browser.startup.homepage_override.mstone": "ignore",
    "datareporting.policy.dataSubmissionEnabled": False,
}


class LoginWindow:
    def __init__(self, folder=None, arguments=()):
        self.folder = Path(folder or os.environ.get("INSIGHTS_LOGIN_DIR") or FOLDER)
        self.arguments = arguments
        self.platform = None           # the platform being signed in to
        self._process = None
        self._cookies = {}
        self._lock = threading.RLock()
        self.saved = self._signed_in()

    @staticmethod
    def available():
        return application("firefox") is not None

    # Signing in

    def open(self, platform):
        program = application("firefox")
        if not program:
            raise Blocked("window_unavailable")
        with self._lock:
            self.close()
            self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            self.folder.chmod(0o700)
            lines = [f'user_pref("{k}", {_js(v)});' for k, v in SETTINGS.items()]
            (self.folder / "user.js").write_text("\n".join(lines) + "\n")
            try:
                self._process = subprocess.Popen(
                    [str(program / "Contents/MacOS/firefox"), "-no-remote", "-profile", str(self.folder),
                     *self.arguments, PLATFORMS[platform].login_page],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    start_new_session=True,             # Ctrl+C reaches it through close() instead
                )
            except OSError as error:
                raise Blocked("window_unavailable") from error
            self.platform = platform

    def wait(self, pause=1.5):
        """Return when the user has signed in, quit the window, or taken too long."""
        process, platform, deadline, seen = self._process, self.platform, time.monotonic() + TIME_LIMIT, 0
        while process and process.poll() is None and time.monotonic() < deadline and seen < 2:
            time.sleep(pause)
            # Seen twice in a row, so the page has time to finish.
            seen = seen + 1 if platform in self._signed_in() else 0
        if process is self._process:
            self.close()

    def close(self):
        """Close the window this app opened, and see who is signed in."""
        with self._lock:
            process, self._process = self._process, None
            if process and process.poll() is None:
                process.terminate()
                try:
                    process.wait(10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            if process:
                self._cookies = {}
                self.saved = self._signed_in()
            self.platform = None

    # Using and deleting logins

    def cookies(self, platform):
        with self._lock:
            if platform not in self.saved:
                return None
            if platform not in self._cookies:
                try:
                    self._settle()
                except sqlite3.Error as error:          # the sign-in window is still open
                    raise Blocked("login_not_found", "Firefox") from error
                self._cookies = read_logins("firefox", self.saved, self.folder)
            return self._cookies.get(platform)

    def forget(self, platform):
        with self._lock:
            self.close()
            site = PLATFORMS[platform]
            with self._database() as database:
                hosts = {h for (h,) in database.execute("SELECT DISTINCT host FROM moz_cookies")}
                gone = [(h,) for h in hosts if any(belongs(h, d) for d in (site.login_domain, *site.login_also))]
                database.executemany("DELETE FROM moz_cookies WHERE host = ?", gone)
            self._cookies.pop(platform, None)
            self.saved = self._signed_in()

    def forget_all(self):
        with self._lock:
            self.close()
            shutil.rmtree(self.folder, ignore_errors=True)
            self._cookies, self.saved = {}, self._signed_in()

    # The profile's cookie file

    @contextlib.contextmanager
    def _database(self):
        with contextlib.closing(sqlite3.connect(self.folder / "cookies.sqlite", timeout=5)) as database:
            with database:
                yield database

    def _settle(self):
        """Move recent changes into the main file, which is the only one the reader opens."""
        with contextlib.closing(sqlite3.connect(self.folder / "cookies.sqlite", timeout=5)) as database:
            database.execute("PRAGMA wal_checkpoint(TRUNCATE)")

    def _signed_in(self):
        """Platforms with a login cookie. Reads names only, from a copy, while the window is open."""
        if not (self.folder / "cookies.sqlite").is_file():
            return ()
        try:
            with tempfile.TemporaryDirectory(prefix="insights-login-") as copy:
                for name in ("cookies.sqlite", "cookies.sqlite-wal"):
                    with contextlib.suppress(FileNotFoundError):
                        shutil.copyfile(self.folder / name, Path(copy) / name)
                with contextlib.closing(sqlite3.connect(Path(copy) / "cookies.sqlite")) as database:
                    found = database.execute("SELECT host, name FROM moz_cookies WHERE value != ''").fetchall()
        except (OSError, sqlite3.Error):
            return ()                  # caught in the middle of a write; the next check will do
        return tuple(
            platform for platform, site in PLATFORMS.items() if site.login_domain
            and any(name in site.login_cookies and belongs(host, site.login_domain) for host, name in found)
        )


def _js(value):
    return str(value).lower() if isinstance(value, bool) else f'"{value}"'
