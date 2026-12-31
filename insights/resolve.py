"""Step 1: turn a pasted link into exactly one post, or reject it."""

import http.client
import ipaddress
import re
import socket
import ssl
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit

from .errors import Rejected, Unreachable
from .platforms import HOSTS, KEPT, PLATFORMS, is_photo, is_short, match_post

MAX_REDIRECTS = 5


@dataclass(frozen=True)
class Post:
    platform: str
    post_id: str
    url: str


def redirect_target(url):
    """Ask one allowed host where a short link goes. Does not follow it."""
    parts = urlsplit(url)
    try:
        addresses = socket.getaddrinfo(parts.hostname, 443, type=socket.SOCK_STREAM)
        if not all(ipaddress.ip_address(a[4][0]).is_global for a in addresses):
            raise Rejected("unsupported_host", parts.hostname)
        connection = http.client.HTTPSConnection(
            parts.hostname, timeout=10, context=ssl.create_default_context()
        )
        try:
            connection.request("GET", parts.path or "/", headers={"User-Agent": "Mozilla/5.0"})
            response = connection.getresponse()
            return response.getheader("Location") if 300 <= response.status < 400 else None
        finally:
            connection.close()
    except (OSError, http.client.HTTPException) as error:
        raise Unreachable(detail=type(error).__name__) from error


def resolve(link, redirect=redirect_target):
    url = find_link(link)
    for _ in range(MAX_REDIRECTS + 1):
        try:
            parts = urlsplit(url)
            host, port = (parts.hostname or "").lower(), parts.port
        except ValueError:
            raise Rejected("not_a_link") from None
        if parts.scheme != "https" or parts.username or parts.password or port not in (None, 443):
            raise Rejected("not_a_link")
        platform = HOSTS.get(host)
        if not platform:
            raise Rejected("unsupported_host", host)

        if host in PLATFORMS[platform].hosts:
            given = dict(parse_qsl(parts.query))
            kept = urlencode({name: given[name] for name in KEPT if name in given})
            for target in (parts.path, f"{parts.path}?{kept}"):
                if found := match_post(platform, host, target):
                    return Post(platform, *found)
            if is_photo(platform, parts.path):
                raise Rejected("photo_post")
            if re.match(r"/(?:login|accounts/login)\b", parts.path):
                if not given.get("next"):
                    raise Rejected("post_blocked")
                url = urljoin(url, given["next"])     # the post the login page would open
                continue                              # checked like any other link
        if not is_short(platform, host, parts.path):
            raise Rejected("not_a_post")

        target = redirect(url)
        if not target:
            raise Rejected("not_a_post")
        url = urljoin(url, target)
    raise Rejected("too_many_redirects")


def find_link(text):
    """Apps often share a sentence with the link inside it."""
    text = text.strip()
    if len(text.split()) > 1 and (found := re.search(r"https://\S+", text)):
        return found[0]
    return text if "://" in text else "https://" + text
