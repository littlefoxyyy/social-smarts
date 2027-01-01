"""The small rules everything else depends on."""

import os
import re
import time

import pytest

from insights.errors import Rejected
from insights.extract.frames import largest_gap, sample_times, sections, spread
from insights.extract.ocr import merge_ocr
from insights.extract.speech import read_vtt
from insights.models.base import Claim
from insights.record import Evidence, Record, Source, number
from insights.render import plain
from insights.resolve import resolve
from insights.verify import remove_failed, verify
from conftest import LINK, report


def never(url):
    raise AssertionError(f"must not contact {url}")


def test_video_link_is_rebuilt_without_tracking():
    post = resolve(" www.tiktok.com/@maker/video/7000000000000000001?utm=x&_r=1 ", never)
    assert (post.post_id, post.url) == ("7000000000000000001", LINK)


@pytest.mark.parametrize("link, code", [
    ("https://www.tiktok.com/@maker", "not_a_post"),
    ("https://www.tiktok.com/foryou", "not_a_post"),
    ("https://tiktok.com.evil.example/@m/video/7000000000000000001", "unsupported_host"),
    ("https://www.tiktok.com@evil.example/@m/video/7000000000000000001", "not_a_link"),
    ("http://www.tiktok.com/@m/video/7000000000000000001", "not_a_link"),
    ("https://www.tiktok.com:8443/@m/video/7000000000000000001", "not_a_link"),
    ("https://127.0.0.1/@m/video/7000000000000000001", "unsupported_host"),
    ("file:///etc/passwd", "not_a_link"),
    ("", "not_a_link"),
])
def test_other_links_are_rejected_without_any_request(link, code):
    with pytest.raises(Rejected) as caught:
        resolve(link, lambda url: None if code == "not_a_post" else never(url))
    assert caught.value.code in {code, "unsupported_host" if link == "" else code}


@pytest.mark.parametrize("link, platform, post_id, url", [
    ("https://youtu.be/YE7VzlLtp-4?si=abc", "youtube", "YE7VzlLtp-4", "https://www.youtube.com/watch?v=YE7VzlLtp-4"),
    ("https://www.youtube.com/watch?list=PL1&v=YE7VzlLtp-4&t=9s", "youtube", "YE7VzlLtp-4", "https://www.youtube.com/watch?v=YE7VzlLtp-4"),
    ("youtube.com/shorts/YE7VzlLtp-4", "youtube", "YE7VzlLtp-4", "https://www.youtube.com/watch?v=YE7VzlLtp-4"),
    ("https://www.instagram.com/reel/Chunk8-jurw/?igsh=x", "instagram", "Chunk8-jurw", "https://www.instagram.com/p/Chunk8-jurw/"),
    ("https://www.instagram.com/nasa/p/BQ0eAlwhDrw/", "instagram", "BQ0eAlwhDrw", "https://www.instagram.com/p/BQ0eAlwhDrw/"),
    ("https://twitter.com/jack/status/20?s=20", "x", "20", "https://x.com/i/status/20"),
    ("https://x.com/jack/status/20/photo/1", "x", "20", "https://x.com/i/status/20"),
    ("https://www.tiktok.com/@maker/photo/7000000000000000001", "tiktok", "7000000000000000001", "https://www.tiktok.com/@maker/video/7000000000000000001"),
    ("https://www.threads.net/@zuck/post/CuXFPIeLLod", "threads", "CuXFPIeLLod", "https://www.threads.com/t/CuXFPIeLLod"),
    ("https://m.facebook.com/watch/?v=274175099429670&ref=x", "facebook", "274175099429670", "https://www.facebook.com/watch/?v=274175099429670"),
    ("https://www.facebook.com/page.name/videos/some-title/3676516585958356/", "facebook", "3676516585958356", "https://www.facebook.com/watch/?v=3676516585958356"),
    ("https://www.facebook.com/page.name/posts/pfbid02abcXYZ", "facebook", "pfbid02abcXYZ", "https://www.facebook.com/page.name/posts/pfbid02abcXYZ"),
    ("https://www.facebook.com/story.php?id=5&story_fbid=77&x=1", "facebook", "77", "https://www.facebook.com/permalink.php?story_fbid=77&id=5"),
    ("https://id.linkedin.com/posts/a-b_c-activity-7151241570371948544-4Gu7?utm=x", "linkedin", "7151241570371948544", "https://www.linkedin.com/posts/a-b_c-activity-7151241570371948544-4Gu7"),
    ("https://www.linkedin.com/feed/update/urn:li:activity:7151241570371948544/", "linkedin", "7151241570371948544", "https://www.linkedin.com/feed/update/urn:li:activity:7151241570371948544"),
    (f"Cek video ini! {LINK}?_r=1 seru banget", "tiktok", "7000000000000000001", LINK),
])
def test_platform_and_post_are_detected(link, platform, post_id, url):
    post = resolve(link, never)
    assert (post.platform, post.post_id, post.url) == (platform, post_id, url)
    assert resolve(url, never) == post           # the clean link leads to the same post


@pytest.mark.parametrize("link", [
    "https://www.youtube.com/@channel", "https://www.youtube.com/abcdefghijk", "https://www.youtube.com/playlist?list=PL1",
    "https://www.instagram.com/nasa/", "https://www.instagram.com/reels/audio/123456/", "https://www.instagram.com/stories/nasa/123456/",
    "https://x.com/jack", "https://www.threads.com/@zuck", "https://www.facebook.com/page.name", "https://www.linkedin.com/in/someone",
])
def test_profiles_playlists_and_feeds_are_not_posts(link):
    with pytest.raises(Rejected) as caught:
        resolve(link, never)
    assert caught.value.code == "not_a_post"


@pytest.mark.parametrize("link, target, platform", [
    ("https://www.instagram.com/share/reel/BAxyz/", "https://www.instagram.com/reel/Chunk8-jurw/", "instagram"),
    ("https://www.facebook.com/share/v/1AbC/", "https://www.facebook.com/reel/1195289147628387/", "facebook"),
    ("https://fb.watch/abc123/", "https://www.facebook.com/watch/?v=274175099429670", "facebook"),
])
def test_share_links_are_followed(link, target, platform):
    assert resolve(link, {link: target}.get).platform == platform
    with pytest.raises(Rejected) as caught:
        resolve(link, lambda url: "https://www.facebook.com/login/")
    assert caught.value.code == "post_blocked"


def test_login_page_names_the_post_but_cannot_lead_elsewhere():
    share, login = "https://www.facebook.com/share/p/1AbC/", "https://www.facebook.com/login/?next="
    post = resolve(share, lambda url: login + "https%3A%2F%2Fwww.facebook.com%2Fpage%2Fposts%2F123")
    assert post.url == "https://www.facebook.com/page/posts/123"
    with pytest.raises(Rejected) as caught:
        resolve(share, lambda url: login + "https%3A%2F%2Fevil.example%2Fpage%2Fposts%2F123")
    assert caught.value.code == "unsupported_host"
    with pytest.raises(Rejected) as caught:
        resolve(share, lambda url: login + "%2Flogin%2F%3Fnext%3D%252Flogin%252F")
    assert caught.value.code == "post_blocked"


def test_short_link_follows_only_allowed_hosts():
    hops = {"https://vt.tiktok.com/ZS1/": LINK + "?share=1"}
    assert resolve("https://vt.tiktok.com/ZS1/", hops.get).url == LINK
    seen = []

    def away(url):
        seen.append(url)
        return "https://evil.example/@m/video/7000000000000000001"

    with pytest.raises(Rejected):
        resolve("https://vt.tiktok.com/ZS1/", away)
    assert seen == ["https://vt.tiktok.com/ZS1/"]
    with pytest.raises(Rejected) as caught:
        resolve("https://vt.tiktok.com/ZS1/", lambda url: "/ZS1/")
    assert caught.value.code == "too_many_redirects"


def test_frame_times_cover_the_video_within_budget():
    assert sample_times(0, 24, [])[:2] == [0.5, 1.5]
    assert len(sample_times(0, 24, [])) == 24
    assert len(sample_times(0, 24, [(3.7, 1)])) == 25
    assert sample_times(0, 0.4, []) == [0.2]
    long = sample_times(0, 600, [(i * 7.0, i) for i in range(1, 80)])
    assert len(long) == 60 and largest_gap(long, 600) <= 20
    parts = sections(1500)
    assert parts == [(0, 600), (600, 1200), (1200, 1500)]


def test_spread_keeps_first_and_last():
    assert spread(list(range(100)), 5) == [0, 25, 50, 74, 99]


def test_prices_that_differ_by_one_digit_stay_separate():
    spans = merge_ocr([(1, ["Rp300,000 ke Ubud"]), (2, ["Rp300,000 ke  ubud"]), (3, ["Rp800,000 ke Ubud"])])
    assert [(s["start_s"], s["end_s"]) for s in spans] == [(1, 2), (3, 3)]


def test_timed_captions(tmp_path):
    file = tmp_path / "a.vtt"
    file.write_text("WEBVTT\n\n1\n00:00:12.000 --> 00:00:16.500\n<b>Parkir</b> dibayar\nterpisah &amp; tunai\n\n"
                    "01:02.250 --> 01:03.000\nSelesai\n")
    assert read_vtt(file) == [(12.0, 16.5, "Parkir dibayar terpisah & tunai", False), (62.25, 63.0, "Selesai", False)]


def record(**changes):
    items = [
        Evidence(kind="speech", text="Parking is paid separately.", start_s=12, end_s=16, method="m"),
        Evidence(kind="ocr", text="From Rp300,000", start_s=2, end_s=3, method="m"),
        Evidence(kind="caption", text="Send your flight number.", method="m"),
    ]
    base = dict(record_id="rec-1", owner="a", coverage={}, evidence=number(items), fingerprint="f",
                source=Source(platform="tiktok", post_id="1", duration_seconds=24, captured_at="now"))
    return Record(**(base | changes))


def test_evidence_order_and_ids():
    assert [(e.id, e.kind) for e in record().evidence] == [("E1", "caption"), ("E2", "ocr"), ("E3", "speech")]


def test_invalid_claims_are_found_and_removed():
    good = Claim(text="Parking costs extra.", evidence=["E3"], quote="parking is  paid separately")
    bad = [Claim(text="x", evidence=["E9"], quote=None), Claim(text="x", evidence=[], quote=None),
           Claim(text="x", evidence=["E1"], quote="Parking is paid separately.")]
    one_sided = Claim(text="x", evidence=["E1", "E1"], quote=None)
    draft = report(evidence=["E3"], observations=[good, *bad], conflicts=[one_sided])
    fixed, removed, answer_failed = remove_failed(draft, verify(draft.model_dump(), record().model_dump()))
    assert fixed.observations == [good] and fixed.conflicts == []
    assert removed == 4 and not answer_failed


def test_time_after_the_end_of_the_video_fails():
    short = record(source=Source(platform="t", post_id="1", duration_seconds=10, captured_at="now"))
    assert verify(report(evidence=["E3"]).model_dump(), short.model_dump())


def test_untrusted_text_cannot_become_html_images_or_links():
    shown = plain("<img src=x> ![a](https://evil.example/?q) [b](c)\n# big **bold** $x$ www.evil.example")
    assert "<" not in shown and "\n" not in shown
    assert re.findall(r"(?<!\\)[\[\]!*$#]", shown.replace("&#", "")) == []
    assert "://" not in shown and "www." not in shown


def test_storage_is_private_per_owner_and_expires(store):
    folder = store.new_folder()
    saved = store.save(record(record_id=folder.name))
    assert folder.stat().st_mode & 0o077 == 0
    assert store.find("a", "tiktok", "1") == saved
    assert store.find("b", "tiktok", "1") is None
    old = time.time() - store.max_age - 5
    os.utime(folder / "record.json", (old, old))
    assert store.find("a", "tiktok", "1") is None and not store.exists(saved)
    store.cleanup()
    assert not folder.exists()
