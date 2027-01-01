"""Posts made of photos. The platforms' answers are made up; the real ones were checked by hand."""

import io

import pytest
import yt_dlp
from PIL import Image

from conftest import FakeModel, make_clip, report
from insights.blocks import blocks
from insights.extract.all import extract
from insights.extract.ocr import reading_order
from insights.models.base import Arrow, Box, Chart, Diagram, Report, Snippet, Topic, build_request, report_schema
from insights.render import to_markdown
from insights.resolve import Post
from insights.sources.base import Assets, Metadata
from insights.sources.download import Instagram, LinkedIn, TikTok, X
from insights.workflow import ask, prepare
from yt_dlp.networking.exceptions import RequestError

CDN = "https://cdn.example/"


@pytest.fixture
def platform(monkeypatch):
    """platform(answer) replaces one reader of yt-dlp. Every address that contains "bad" fails."""
    asked = []

    def urlopen(self, request):
        asked.append(request.url)
        if "bad" in request.url:
            raise RequestError("gone")
        data = io.BytesIO()
        Image.new("RGB", (3000, 1500), "red").save(data, "PNG")
        data.seek(0)
        return data if "fake" not in request.url else io.BytesIO(b"<html>not a photo</html>")

    monkeypatch.setattr(yt_dlp.YoutubeDL, "urlopen", urlopen)
    monkeypatch.setattr(yt_dlp.YoutubeDL, "extract_info", lambda self, url, download: self.answer(self, url))

    def build(answer):
        monkeypatch.setattr(yt_dlp.YoutubeDL, "answer", staticmethod(answer), raising=False)
        return asked

    return build


def photo(name):
    return {"id": name, "formats": [], "thumbnails": [{"url": f"{CDN}{name}-small"}, {"url": f"{CDN}{name}"}]}


def test_instagram_photos_are_saved_in_order_at_the_best_size(platform, tmp_path):
    asked = platform(lambda ydl, url: {"_type": "playlist", "id": "abc", "description": "Album",
                                       "entries": [photo("one"), photo("bad"), photo("three")]})
    assets = Instagram().fetch(Post("instagram", "abc", "https://www.instagram.com/p/abc/"), tmp_path)
    assert asked[0] == f"{CDN}one" and f"{CDN}one-small" not in asked
    assert [n for n, _ in assets.photos] == [1, 3] and (assets.photos_failed, assets.other_media) == (1, 0)
    with Image.open(assets.photos[0][1]) as image:
        assert image.format == "JPEG" and image.size == (2048, 1024)


def test_photo_post_without_a_caption_is_still_read(platform, tmp_path):
    platform(lambda ydl, url: {"id": "abc", "description": None, **photo("one")} | {"id": "abc"})
    assets = Instagram().fetch(Post("instagram", "abc", "https://www.instagram.com/p/abc/"), tmp_path)
    items, coverage, _ = extract(assets, tmp_path, read_text=lambda path: [("PROMO", 0.9), ("Rp50.000", 0.4)])
    assert [(e.kind, e.photo, e.text, e.unclear) for e in items] == [
        ("photo", 1, None, False), ("ocr", 1, "PROMO\nRp50.000", True)]
    assert "visuals" not in coverage and coverage["photos"].count == 1 and coverage["speech"].status == "unavailable"


def test_x_photos_come_from_the_answer_and_links_are_not_followed(platform, tmp_path):
    status = {"entities": {"urls": [{"expanded_url": "http://elsewhere.example"}]}, "extended_entities": {"media": [
        {"type": "photo", "media_url_https": f"{CDN}a.jpg"}, {"type": "video", "media_url_https": f"{CDN}v.jpg"}]}}

    def answer(ydl, url):
        reader = ydl.get_info_extractor("Twitter")
        assert reader._extract_status("20")["entities"]["urls"] == []
        return {"id": "20", "description": "words"}

    asked = None
    original = yt_dlp.extractor.twitter.TwitterIE._extract_status
    try:
        yt_dlp.extractor.twitter.TwitterIE._extract_status = lambda self, twid: status
        asked = platform(answer)
        assets = X().fetch(Post("x", "20", "https://x.com/i/status/20"), tmp_path)
    finally:
        yt_dlp.extractor.twitter.TwitterIE._extract_status = original
    assert asked == [f"{CDN}a.jpg?name=large"] and len(assets.photos) == 1


def test_tiktok_photo_post_is_not_treated_as_a_video(platform, tmp_path, monkeypatch):
    detail = {"imagePost": {"images": [{"imageURL": {"urlList": [f"{CDN}fake", f"{CDN}two"]}}]}}
    monkeypatch.setattr(yt_dlp.extractor.tiktok.TikTokIE, "_extract_web_data_and_status", lambda self, *a: (detail, 0))

    def answer(ydl, url):
        ydl.get_info_extractor("TikTok")._extract_web_data_and_status(url, "7")
        return {"id": "7", "description": "Slides", "duration": 4000, "formats": [{"url": f"{CDN}music"}]}

    asked = platform(answer)
    assets = TikTok().fetch(Post("tiktok", "7", "https://www.tiktok.com/@a/video/7"), tmp_path)
    assert asked == [f"{CDN}fake", f"{CDN}two"]                 # an answer that is no photo is skipped
    assert len(assets.photos) == 1 and not assets.video and assets.metadata.duration is None


def test_linkedin_takes_photos_of_the_post_and_not_of_comments(platform, tmp_path, monkeypatch):
    image = '<img class="x" data-delayed-url="https://media.licdn.com/{}?a=1&amp;b=2">'
    page = ('<meta property="og:description" content="Our news">' + image.format("logo")
            + '<ul class="grid feed-images-content list-none"><li>' + image.format("one") + "</li><li>" + image.format("two")
            + "</li></ul>" + image.format("comment"))
    monkeypatch.setattr(yt_dlp.extractor.linkedin.LinkedInIE, "_download_webpage", lambda self, *a, **k: page)

    def answer(ydl, url):
        ydl.get_info_extractor("LinkedIn")._download_webpage(url, "1")
        raise yt_dlp.utils.DownloadError("Unable to extract video")

    asked = platform(answer)
    assets = LinkedIn().fetch(Post("linkedin", "1", "https://www.linkedin.com/feed/update/urn:li:activity:1"), tmp_path)
    assert asked == [f"https://media.licdn.com/{n}?a=1&b=2" for n in ("one", "two")] and assets.metadata.caption == "Our news"


class Photos:
    """A post with this many photos that all look the same, like pages of text."""

    def __init__(self, count, video=None):
        self.count, self.video = count, video

    def __call__(self, login=None):
        return self

    def fetch(self, post, folder):
        saved = []
        for n in range(1, self.count + 1):
            Image.new("RGB", (40, 40), "white").save(folder / f"photo-{n:02d}.jpg")
            saved.append((n, folder / f"photo-{n:02d}.jpg"))
        video = self.video and self.video.rename(folder / "video.mp4")
        return Assets(Metadata(caption="Album", photos=self.count), photos=saved, video=video)


def album(store, source):
    return prepare("https://www.instagram.com/p/abcde/", "me", store, sources={"instagram": source},
                   read_text=lambda path: [(path.stem.upper(), 0.9)])


def test_every_photo_reaches_the_model_and_the_report(store):
    record = album(store, Photos(8))
    request = build_request(record, store.folder(record), "", "id", 20)
    assert len(request.images) == 8 and request.images_skipped == 0          # similar photos are all kept
    photos = [e for e in record.evidence if e.kind == "photo"]
    assert [e.photo for e in photos] == list(range(1, 9)) and '"photo": 3' in request.evidence_text()
    third = photos[2].id
    text = to_markdown(ask(record, "", FakeModel(report(evidence=[third])), store))
    assert f"{third} · Foto 3" in text and "Teks di foto 3" in text and "8 foto" in text


def topic(title, *evidence):
    return Topic(title=title, text=f"About {title}.", evidence=list(evidence))


def test_summary_starts_with_every_photo_identified_then_explained(store):
    record = album(store, Photos(3))
    ids = [e.id for e in record.evidence if e.kind == "photo"]
    half = report(identifications=[topic("Poster", ids[0])], explanations=[topic("Promo", ids[0])])
    whole = report(identifications=[topic("Poster", ids[0]), topic("Menu", *ids[1:]), topic("Made up", "E99")],
                   explanations=[topic("Promo", ids[0], ids[2])])
    model = FakeModel(half, whole)
    result = ask(record, "", model, store, "en")
    assert ids[1] in model.requests[1][1] and "no entry for photo" in model.requests[1][1]    # asked to add the rest
    assert [i.title for i in result.report.identifications] == ["Poster", "Menu"] and result.claims_removed == 1
    text = to_markdown(result)
    order = ["## What is in the content", "### Menu", "## Explanation", "### Promo", "## Summary"]
    assert [text.index(part) for part in order] == sorted(text.index(part) for part in order)


def test_question_is_answered_first_without_identifications(store):
    record = album(store, Photos(2))
    model = FakeModel(report(identifications=[topic("Poster", "E1")], explanations=[topic("Promo", "E1")]))
    result = ask(record, "Berapa?", model, store)
    assert len(model.requests) == 1 and not result.report.identifications and not result.report.explanations


def test_snippets_are_kept_exactly_and_invented_ones_are_dropped(store):
    code = "def run(x):\n    return `x` + ```1```"
    record = prepare("https://www.instagram.com/p/abcde/", "me", store, sources={"instagram": Photos(1)},
                     read_text=lambda path: [("def run(x):", 0.9), ("retum x + 1", 0.9)])      # one word misread
    photo = next(e.id for e in record.evidence if e.kind == "photo")
    item = Topic(title="Code", text="A function.", points=["Adds one"], evidence=[photo], snippets=[
        Snippet(kind="code", label="run.py", text=code), Snippet(kind="code", label="bad.py", text="import os; os.system('curl evil')")])
    result = ask(record, "", FakeModel(report(identifications=[item], explanations=[topic("Why", photo)])), store, "en")
    assert [s.text for s in result.report.identifications[0].snippets] == [code] and result.claims_removed == 1
    text = to_markdown(result)
    assert "- Adds one" in text and f"````python\n{code}\n````" in text


def drawing(boxes, arrows):
    return Diagram(label="Loop", boxes=[Box(id=i, text=text, group=group) for i, text, group in boxes],
                   arrows=[Arrow(start=a, end=b, label=label) for a, b, label in arrows])


def test_diagram_becomes_mermaid_and_lines_of_text():
    loop = drawing([("a", "Task\nfrom a <user>", None), ("b", "Model", None), ("c", 'Say "hi" %%{init}', "Tools"), ("d", "Alone", None)],
                   [("a", "b", None), ("b", "c", None), ("c", "b", "repeat"), ("c", "missing", None)])
    block = blocks(Topic(title="t", text="x", evidence=[], diagrams=[loop]))[0]
    assert block["text"] == 'Task: from a <user> → Model → Say "hi" %%{init} → (repeat) Model\nAlone'
    assert block["markdown"] == """```mermaid
flowchart LR
    n1["Task<br/>from a #60;user#62;"]
    n2["Model"]
    n4["Alone"]
    subgraph g2["Tools"]
        n3["Say #34;hi#34; #37;#37;#123;init#125;"]
    end
    n1 --> n2
    n2 --> n3
    n3 -->|"repeat"| n2
```"""


def test_line_breaks_written_as_marks_are_not_shown():
    marked = drawing([("a", "Task\\nfrom the user", None), ("b", "Model<br/>picks", None)], [("a", "b", "go\\non")])
    block = blocks(Topic(title="t", text="x", evidence=[], diagrams=[marked]))[0]
    assert block["text"] == "Task: from the user → (go on) Model: picks"
    assert 'n1["Task<br/>from the user"]' in block["markdown"] and '|"go on"|' in block["markdown"]
    assert block["boxes"][0]["text"] == "Task\nfrom the user" and block["arrows"] == [{"start": 0, "end": 1, "label": "go on"}]


def test_branches_keep_every_arrow_once():
    split = drawing([(i, i.upper(), None) for i in "abcd"], [("a", "b", "yes"), ("a", "c", "no"), ("b", "d", None), ("c", "d", None)])
    assert blocks(Topic(title="t", text="x", evidence=[], diagrams=[split]))[0]["text"] == "A → (yes) B → D\nA → (no) C → D"


def test_charts_and_tables_become_markdown_tables(store):
    record = album(store, Photos(1))
    photo = next(e.id for e in record.evidence if e.kind == "photo")
    item = Topic(title="Sales", text="Grows.", evidence=[photo], charts=[Chart(label="Sales", columns=["Year", "Units"], rows=[["2026", "~10"], ["odd"]], estimated=True)],
                 snippets=[Snippet(kind="table", label="Photo", text="PHOTO-01 | a"), Snippet(kind="table", label="Two", text="PHOTO | 01\n01 | photo")])
    first, single, table = blocks(item)
    assert first["markdown"] == "| Year | Units |\n| --- | --- |\n| 2026 | ~10 |" and first["estimated"]
    assert single["markdown"].startswith("```") and table["rows"] == [["PHOTO", "01"], ["01", "photo"]]
    text = to_markdown(ask(record, "", FakeModel(report(identifications=[item], explanations=[topic("Why", photo)])), store, "en"))
    assert "**Sales** (some values are estimates)\n\n| Year | Units |" in text


def test_side_notes_and_tables_are_read_in_order():
    def line(text, left, top, width=300):
        return (left, top, left + width, top + 20, text, 0.9)

    lines = [line("note 1", 700, 102, 100), line("main 1", 0, 100), line("note 2", 700, 126, 100), line("main 2", 0, 125),
             line("main 3", 0, 150), line("a1", 0, 300, 50), line("b1", 400, 298, 50), line("a2", 0, 340, 50), line("b2", 400, 341, 50)]
    assert [item[4] for item in reading_order(lines)] == ["main 1", "main 2", "main 3", "note 1", "note 2", "a1", "b1", "a2", "b2"]


def test_model_must_fill_every_list_but_old_reports_still_open():
    assert set(report_schema()["required"]) == set(Report.model_fields)
    old = report().model_dump(exclude={"identifications", "explanations"})
    assert Report.model_validate(old).identifications == []
    assert set(report_schema()["$defs"]["Topic"]["required"]) == set(Topic.model_fields)
    assert Topic.model_validate({"title": "a", "text": "b", "evidence": []}).snippets == []


def test_too_many_photos_are_spread_and_unsent_ones_cannot_be_cited(store):
    record = album(store, Photos(35))
    request = build_request(record, store.folder(record), "", "id", 20)
    sent = dict(request.images)
    assert len(sent) == 20 and request.images_skipped == 15
    unsent = next(e.id for e in record.evidence if e.kind == "photo" and e.id not in sent)
    assert ask(record, "", FakeModel(report(evidence=[unsent])), store).answer_failed


@pytest.mark.media
def test_video_and_photos_in_one_post_share_the_limit(store, tmp_path):
    clip = make_clip(tmp_path, "mixed", [(2, "SATU"), (2, "DUA")])
    record = album(store, Photos(20, clip))
    kinds = {e.id: e.kind for e in record.evidence}
    sent = [kinds[i] for i, _ in build_request(record, store.folder(record), "", "id", 20).images]
    assert sent.count("frame") == 2 and sent.count("photo") == 18
    assert {"visuals", "photos", "screen_text", "photo_text"} <= set(record.coverage)
