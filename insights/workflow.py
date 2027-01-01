"""The only place where the steps are put in order.

prepare() and prepare_upload() turn one post into an evidence record.
ask() turns a record into a checked report and cannot reach the platform.
"""

import shutil
from dataclasses import dataclass

from .errors import Blocked, ModelError, Unreachable
from .extract.all import extract
from .models.base import Answer, BadFormat, Report, build_request
from .record import Record, Source, now, number
from .resolve import redirect_target, resolve
from .sources.download import Facebook, Instagram, LinkedIn, TikTok, Unreadable, X, YouTube
from .sources.upload import Upload
from .verify import remove_failed, remove_invented, unidentified, verify

SOURCES = {
    "tiktok": TikTok,
    "instagram": Instagram,
    "x": X,
    "linkedin": LinkedIn,
    "youtube": YouTube,
    "facebook": Facebook,
    "threads": Unreadable,
}


@dataclass(frozen=True)
class Result:
    report: Report
    record: Record
    question: str
    language: str
    model: str
    provider: str
    images_sent: int
    images_skipped: int
    claims_removed: int
    answer_failed: bool


def _quiet(state):
    pass


def prepare(link, owner, store, progress=_quiet, refresh=False, sources=None,
            redirect=redirect_target, login=None, **extractors):
    """login(platform) returns cookies the user chose to share, or None."""
    progress("resolving")
    post = resolve(link, redirect)
    make = (sources or SOURCES)[post.platform]
    source = make(lambda: login(post.platform)) if login else make()
    return _prepare(post, source, owner, store, progress, refresh, extractors)


def prepare_upload(owner, store, video=None, text=None, progress=_quiet, **extractors):
    progress("resolving")
    source = Upload(video, text)
    return _prepare(source.post(), source, owner, store, progress, False, extractors)


def _prepare(post, source, owner, store, progress, refresh, extractors):
    store.cleanup()
    saved = store.find(owner, post.platform, post.post_id)
    progress("fetching")
    if saved and not refresh:
        try:
            unchanged = source.metadata(post).fingerprint() == saved.fingerprint
        except Unreachable as error:
            error.saved = saved
            raise
        if unchanged:
            progress("ready")
            return saved

    folder = store.new_folder()
    try:
        assets = source.fetch(post, folder)
        progress("extracting")
        items, coverage, duration = extract(assets, folder, **extractors)
        if not items:
            raise Blocked("no_evidence")
        metadata = assets.metadata
        record = Record(
            record_id=folder.name,
            owner=owner,
            source=Source(
                platform=post.platform, post_id=post.post_id, url=post.url,
                author=metadata.author, duration_seconds=duration, captured_at=now(),
                **metadata.counts,
            ),
            coverage=coverage,
            evidence=number(items),
            video=assets.video.name if assets.video else None,
            fingerprint=metadata.fingerprint(),
        )
        store.save(record)
    except BaseException:
        # Also covers a cancelled run: never leave half a record behind.
        shutil.rmtree(folder, ignore_errors=True)
        raise
    progress("ready")
    return record


def ask(record, question, model, store, language="id", progress=_quiet):
    if not store.exists(record):
        raise ModelError("record_expired")
    progress("answering")
    request = build_request(record, store.folder(record), question, language, model.max_images)
    visible = request.record.model_dump()

    report, name, errors = None, model.name, []
    for _attempt in range(2):              # one correction at most
        try:
            report, name = model.analyze(request)
        except BadFormat as error:
            report, errors = None, [("report", str(error))]
        else:
            errors = verify(report.model_dump(), visible)
            if not request.question:
                errors += unidentified(report.model_dump(), visible)
            if not errors:
                break
        request.corrections = [f"{path}: {problem}" for path, problem in errors]
        request.previous = report.model_dump_json() if report else None
    if report is None:
        raise ModelError("model_bad_format")

    report, removed, answer_failed = remove_failed(report, errors)
    report, invented = remove_invented(report, request.record)
    removed += invented
    if request.question:                   # a question gets its answer first and nothing before it
        report = report.model_copy(update={"identifications": [], "explanations": []})
    if answer_failed:
        empty = Answer(status="unanswerable", text="", evidence=[])
        report = report.model_copy(update={"answer": empty})
    progress("ready")
    return Result(
        report=report, record=record, question=request.question, language=language, model=name,
        provider=model.provider, images_sent=len(request.images),
        images_skipped=request.images_skipped, claims_removed=removed, answer_failed=answer_failed,
    )
