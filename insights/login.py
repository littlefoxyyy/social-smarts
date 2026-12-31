"""Use a login the user already has in their own browser, only when they ask.

Passwords are never seen. Only the chosen platforms' cookies are kept, in memory,
until the user disconnects. They are never logged or sent to a model. window.py keeps
logins between runs, in a browser profile of its own.
"""

from pathlib import Path

from yt_dlp.cookies import extract_cookies_from_browser

from .errors import Blocked
from .platforms import PLATFORMS

SUPPORT = Path.home() / "Library" / "Application Support"
BROWSERS = {
    "firefox": ("Firefox", SUPPORT / "Firefox", "Firefox.app"),
    "chrome": ("Chrome", SUPPORT / "Google" / "Chrome", "Google Chrome.app"),
    "edge": ("Edge", SUPPORT / "Microsoft Edge", "Microsoft Edge.app"),
    "brave": ("Brave", SUPPORT / "BraveSoftware" / "Brave-Browser", "Brave Browser.app"),
}   # Safari is left out: macOS would need full disk access for the terminal.


def installed():
    """Browsers the user can sign in with. Data left by a deleted browser does not count."""
    return {name: label for name, (label, folder, _) in BROWSERS.items() if folder.is_dir() and application(name)}


def application(browser):
    places = (Path("/Applications"), Path.home() / "Applications")
    return next((p / BROWSERS[browser][2] for p in places if (p / BROWSERS[browser][2]).is_dir()), None)


def read_logins(browser, platforms, profile=None):
    """Read the browser once. Returns {platform: cookies} for those signed in there."""
    if browser not in BROWSERS:
        raise Blocked("login_not_found")
    label = BROWSERS[browser][0]
    try:
        everything = [c for c in extract_cookies_from_browser(browser, profile and str(profile), Silent()) if not c.is_expired()]
    except Exception as error:         # locked, missing or in an unknown format
        raise Blocked("login_not_found", label) from error
    found = {}
    for name in platforms:
        site = PLATFORMS[name]
        cookies = [c for c in everything if site.login_domain and belongs(c.domain, site.login_domain)]
        if any(c.name in site.login_cookies and c.value for c in cookies):
            found[name] = cookies
    if not found:
        raise Blocked("login_not_found", label)
    return found


def belongs(cookie_domain, domain):
    host = cookie_domain.lstrip(".").lower()
    return host == domain or host.endswith("." + domain)


class Silent:
    def debug(self, message): ...
    def info(self, message): ...
    def warning(self, message, only_once=False): ...
    def error(self, message): ...
