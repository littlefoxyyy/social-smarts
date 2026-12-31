"""Which links belong to which platform. To add one, add an entry here."""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Platform:
    label: str
    hosts: tuple[str, ...]              # exact host names, never "ends with"
    posts: tuple[tuple[str, str], ...]  # (pattern, clean link built from its groups)
    short: str | None = None            # paths that redirect to a post
    short_hosts: tuple[str, ...] = ()   # hosts where every path redirects to a post
    photo: str | None = None            # posts known to be unsupported
    login_domain: str | None = None     # None when a login would not help
    login_cookies: tuple[str, ...] = () # any of these means "signed in"
    login_also: tuple[str, ...] = ()    # further domains to clear when disconnecting
    login_page: str | None = None       # where the user signs in


# Patterns match the whole path, followed by the few parameters in KEPT.
# A pattern that starts with // also names its host.
KEPT = ("v", "story_fbid", "id")

PLATFORMS = {
    "tiktok": Platform(
        "TikTok",
        ("tiktok.com", "www.tiktok.com", "m.tiktok.com"),
        ((r"/@(?P<user>[\w.-]*)/video/(?P<post>\d{5,25})/?", "https://www.tiktok.com/@{user}/video/{post}"),),
        short=r"/t/[\w-]+/?",
        short_hosts=("vt.tiktok.com", "vm.tiktok.com"),
        photo=r"/@[\w.-]*/photo/\d+/?",
        login_domain="tiktok.com", login_cookies=("sessionid",),
        login_page="https://www.tiktok.com/login",
    ),
    "youtube": Platform(
        "YouTube",
        ("youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"),
        ((r"/watch/?\?v=(?P<post>[\w-]{11})", "https://www.youtube.com/watch?v={post}"),
         (r"/(?:shorts|live|embed)/(?P<post>[\w-]{11})/?", "https://www.youtube.com/watch?v={post}"),
         (r"//youtu\.be/(?P<post>[\w-]{11})/?", "https://www.youtube.com/watch?v={post}")),
        login_domain="youtube.com", login_cookies=("SID", "__Secure-3PSID"),
        login_also=("google.com", "google.co.id"),
        # Google signs in, then passes the login on to YouTube.
        login_page="https://accounts.google.com/ServiceLogin?service=youtube&continue=https%3A%2F%2Fwww.youtube.com%2F",
    ),
    "instagram": Platform(
        "Instagram",
        ("instagram.com", "www.instagram.com", "m.instagram.com"),
        ((r"(?:/(?!share/)[\w.]+)?/(?:p|tv|reels?)/(?P<post>[\w-]{5,40})/?", "https://www.instagram.com/p/{post}/"),),
        short=r"/share/(?:(?:p|reel)/)?[\w-]+/?",
        login_domain="instagram.com", login_cookies=("sessionid",),
        login_page="https://www.instagram.com/accounts/login/",
    ),
    "x": Platform(
        "X",
        ("x.com", "www.x.com", "mobile.x.com", "twitter.com", "www.twitter.com", "mobile.twitter.com"),
        ((r"/(?:\w+|i/web)/status/(?P<post>\d{1,25})(?:/(?:photo|video)/\d)?/?", "https://x.com/i/status/{post}"),),
        login_domain="x.com", login_cookies=("auth_token",),
        login_page="https://x.com/login",
    ),
    "threads": Platform(
        "Threads",
        ("threads.com", "www.threads.com", "threads.net", "www.threads.net"),
        ((r"/(?:@[\w.]+/post|t)/(?P<post>[\w-]{5,40})(?:/media)?/?", "https://www.threads.com/t/{post}"),),
    ),
    "facebook": Platform(
        "Facebook",
        ("facebook.com", "www.facebook.com", "m.facebook.com", "web.facebook.com"),
        ((r"/reel/(?P<post>\d+)/?", "https://www.facebook.com/reel/{post}"),
         (r"/(?:watch/?|video\.php)\?v=(?P<post>\d+)(?:&.*)?", "https://www.facebook.com/watch/?v={post}"),
         (r"/[\w.-]+/videos/(?:[^/?]+/)?(?P<post>\d+)/?", "https://www.facebook.com/watch/?v={post}"),
         (r"/groups/(?P<user>[\w.-]+)/(?:posts|permalink)/(?P<post>\d+)/?", "https://www.facebook.com/groups/{user}/posts/{post}/"),
         (r"/(?P<user>[\w.-]+)/posts/(?:[^/?]+/)?(?P<post>pfbid\w+|\d+)/?", "https://www.facebook.com/{user}/posts/{post}"),
         (r"/(?:permalink|story)\.php\?story_fbid=(?P<post>pfbid\w+|\d+)&id=(?P<user>\d+)",
          "https://www.facebook.com/permalink.php?story_fbid={post}&id={user}")),
        short=r"/share/(?:[vrp]/)?[\w-]+/?",
        short_hosts=("fb.watch",),
        login_domain="facebook.com", login_cookies=("c_user",),
        login_page="https://www.facebook.com/login/",
    ),
    "linkedin": Platform(
        "LinkedIn",
        ("linkedin.com", "www.linkedin.com", "m.linkedin.com", "id.linkedin.com"),
        ((r"/posts/(?P<user>[^/?]+)-(?P<post>\d{10,25})-(?P<tail>[\w-]{4})/?", "https://www.linkedin.com/posts/{user}-{post}-{tail}"),
         (r"/feed/update/urn:li:activity:(?P<post>\d{10,25})/?", "https://www.linkedin.com/feed/update/urn:li:activity:{post}")),
        login_domain="linkedin.com", login_cookies=("li_at",),
        login_page="https://www.linkedin.com/login",
    ),
}

HOSTS = {host: name for name, p in PLATFORMS.items() for host in (*p.hosts, *p.short_hosts)}


def match_post(platform, host, target):
    """Return (post ID, clean link), or None when the link is not one post."""
    for pattern, link in PLATFORMS[platform].posts:
        if match := re.fullmatch(pattern, f"//{host}{target}" if pattern.startswith("//") else target, re.ASCII):
            return match["post"], link.format(**match.groupdict())
    return None


def is_short(platform, host, path):
    p = PLATFORMS[platform]
    return host in p.short_hosts or bool(p.short and re.fullmatch(p.short, path, re.ASCII))


def is_photo(platform, path):
    pattern = PLATFORMS[platform].photo
    return bool(pattern and re.fullmatch(pattern, path, re.ASCII))
