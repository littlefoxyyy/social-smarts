"""Local web server for the interface in web/. All work happens in insights/workflow.py."""

import asyncio
import contextlib
import logging
import os
import secrets
import socket
import sys
import tempfile
import time
import webbrowser
from dataclasses import dataclass, field
from pathlib import Path

import uvicorn
from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from insights.account import Clerk
from insights.database import D1
from insights.errors import InsightsError
from insights.friends import Friends
from insights.groups import GROUP_ID, Groups
from insights.history import ID, History
from insights.labels import Labels
from insights.login import installed, read_logins
from insights.models.antigravity import MAX_IMAGES, Antigravity
from insights.platforms import HOSTS, PLATFORMS
from insights.blocks import blocks
from insights.render import coverage_rows, lead_sections, section_order, to_json, to_markdown
from insights.settings import MissingSettings, load, public_host
from insights.sources.upload import SUFFIXES
from insights.store import Store
from insights.text import LANGUAGES, TEXT, describe_as_hosted, problem
from insights.window import LoginWindow
from insights.workflow import ask, prepare, prepare_upload

WEB = Path(__file__).resolve().parent / "web"
PORT = 8600
COOKIE = "insights_session"
MAX_UPLOAD = 500 * 1024 * 1024
IDLE_SECONDS = 10 * 60            # an open page checks in every 30 seconds
MAX_JOBS = 3                      # posts and questions worked on at once; others wait
SECURITY = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}
log = logging.getLogger("insights")


def content_policy(clerk_domain):
    """Nothing loads from other sites except what Clerk documents for its sign-in form."""
    protect = "https://*.protect.clerk.com"
    return (
        "default-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'; "
        f"script-src 'self' https://{clerk_domain} https://challenges.cloudflare.com {protect}; "
        f"connect-src 'self' https://{clerk_domain} {protect}:*; "
        f"frame-src https://challenges.cloudflare.com {protect}; "
        "img-src 'self' data: https://img.clerk.com; style-src 'self' 'unsafe-inline'; worker-src 'self' blob:"
    )


@dataclass
class Session:
    user: str                     # the Clerk user this page belongs to
    owner: str = field(default_factory=lambda: f"app-{secrets.token_hex(16)}")
    seen: float = field(default_factory=time.monotonic)
    step: str | None = None       # the step in progress, or None when idle
    record: object = None
    link: str | None = None
    entry: str | None = None      # its ID in the user's history, once saving has started
    shared_by: str | None = None  # the friend or group member whose entry is open, until the user has an own copy
    logins: dict = field(default_factory=dict, repr=False)   # platform -> (browser, cookies), memory only
    results: list = field(default_factory=list)
    question: str = ""            # the latest question, kept for "try again"
    language: str = "id"
    error: InsightsError | None = None
    upload: Path | None = None
    task: asyncio.Task | None = None

    def drop_upload(self):
        if self.upload:
            self.upload.unlink(missing_ok=True)
            self.upload = None

    def clear(self):
        self.record, self.results, self.link, self.entry, self.error = None, [], None, None, None
        self.shared_by = None


def create_app(clerk, history, store=None, accounts=None, idle_seconds=IDLE_SECONDS, window=None, host=None):
    """host is the public name of a hosted site, reached over HTTPS. Without it, only this computer can connect."""
    security = {**SECURITY, "Content-Security-Policy": content_policy(clerk.domain)}
    window = window or LoginWindow()
    window_error = window_task = None
    window_cancelled = False
    friends, labels = Friends(history.database), Labels(history.database)
    groups = Groups(history.database, friends)
    store = store or Store()
    accounts = accounts or Antigravity()          # every user's own Gemini login
    sessions: dict[str, Session] = {}
    jobs = asyncio.Semaphore(MAX_JOBS)
    uploads = tempfile.TemporaryDirectory(prefix="insights-upload-")

    # Sessions

    def end(key):
        session = sessions.pop(key)
        session.drop_upload()
        store.delete_owner(session.owner)

    async def remove_idle():
        while True:
            await asyncio.sleep(min(30, idle_seconds))
            for key, session in list(sessions.items()):
                if not session.step and time.monotonic() - session.seen > idle_seconds:
                    end(key)

    @contextlib.asynccontextmanager
    async def lifespan(app):
        sweeper = asyncio.create_task(remove_idle())
        yield
        sweeper.cancel()
        for key in list(sessions):
            end(key)
        uploads.cleanup()
        await asyncio.to_thread(accounts.close)
        await asyncio.to_thread(window.close)

    def from_page(request):
        """Another website cannot send this header, so it cannot act for the user."""
        if request.headers.get("x-insights") != "1":
            raise HTTPException(403)

    def signed_in(endpoint):
        """Let a request through only with a valid Clerk token."""
        async def checked(request):
            scheme, _, token = request.headers.get("authorization", "").partition(" ")
            try:
                user = await asyncio.to_thread(clerk.user, token) if scheme == "Bearer" else None
            except InsightsError as error:
                raise HTTPException(503) from error
            if not user:
                raise HTTPException(401)
            request.state.user = user
            return await endpoint(request)

        return checked

    def current(request, changes=False, token=True):
        """The page's session. Only media and downloads, which cannot send a token, go without one."""
        session = sessions.get(request.cookies.get(COOKIE, ""))
        if not session or (token and getattr(request.state, "user", None) != session.user):
            raise HTTPException(401)
        if changes:
            from_page(request)
            if session.step:
                raise HTTPException(409)
        session.seen = time.monotonic()
        if session.record and not store.exists(session.record):
            session.clear()
            session.error = InsightsError("record_expired")
        return session

    # Work

    def start(session, work, heavy=False):
        """Run one piece of work in a thread. The page polls session.step."""
        session.error, session.step = None, "resolving"

        def progress(step):
            if step != "ready":
                session.step = step

        async def run():
            try:
                async with jobs if heavy else contextlib.nullcontext():
                    await asyncio.to_thread(work, progress)
            except InsightsError as error:
                session.error = error
            except Exception:
                log.exception("unexpected problem")
                session.error = InsightsError()
            finally:
                session.step = None
                session.seen = time.monotonic()

        session.task = asyncio.create_task(run())

    def answer(session, progress):
        model = accounts.account(session.user).model()
        session.results.append(
            ask(session.record, session.question, model, store, session.language, progress)
        )
        save(session, progress)

    def save(session, progress):
        progress("saving")
        # Someone else's entry has no ID here, so a new question makes the user's own copy.
        session.entry, session.shared_by = session.entry or history.new_id(), None
        history.save(session.user, session.entry, session.record, store.folder(session.record),
                     session.results, session.link)

    def describe(session):
        error = session.error
        return {
            "step": session.step,
            "gemini": accounts.account(session.user).state(),
            "logins": dict.fromkeys(window.saved, "window") | {name: browser for name, (browser, _) in session.logins.items()},
            "window": window.platform,
            "window_error": window_error and {k: problem(window_error, k) for k in LANGUAGES},
            "question": session.question,
            "shared_by": session.shared_by,
            "error": error and {
                "code": error.code,
                "text": {k: problem(error, k) for k in LANGUAGES},
                "saved": getattr(getattr(error, "saved", None), "source", None)
                and error.saved.source.captured_at,
            },
            "post": session.record and describe_post(session),
            "results": [describe_result(r) for r in session.results],
        }

    def describe_post(session):
        record = session.record
        last = session.results[-1] if session.results else None
        return {
            "id": record.record_id[-8:],
            "source": record.source.model_dump(include={"platform", "url", "author", "duration_seconds", "captured_at"}),
            "has_video": bool(record.video),
            "can_refresh": bool(session.link),
            "coverage": {k: coverage_rows(record, k, last) for k in LANGUAGES},
            "evidence": [
                e.model_dump(include={"id", "kind", "text", "photo", "start_s", "end_s", "unclear"}) for e in record.evidence
            ],
        }

    def describe_result(result):
        report = result.report.model_dump()
        for name in ("identifications", "explanations"):
            for shown, topic in zip(report[name], getattr(result.report, name)):
                shown["blocks"] = blocks(topic)
        return {
            "question": result.question,
            "lead": lead_sections(result.question),
            "sections": section_order(result.question),
            "model": result.model,
            "answer_failed": result.answer_failed,
            "claims_removed": result.claims_removed,
            **report,
        }

    # Pages and API

    async def index(request):
        return FileResponse(WEB / "index.html")

    def leave(request):
        """End this browser's session. One that is still working is removed later, when idle."""
        key = request.cookies.get(COOKIE)
        if key in sessions and not sessions[key].step:
            end(key)

    async def sign_in(request):
        from_page(request)
        session = sessions.get(request.cookies.get(COOKIE, ""))
        if session and session.user == request.state.user:
            return JSONResponse(describe(current(request)))
        leave(request)
        key = secrets.token_urlsafe(32)
        sessions[key] = Session(request.state.user)
        response = JSONResponse(describe(sessions[key]))
        response.set_cookie(COOKIE, key, httponly=True, samesite="strict", secure=bool(host))
        return response

    async def sign_out(request):
        from_page(request)
        leave(request)
        response = Response(status_code=204)
        response.delete_cookie(COOKIE, httponly=True, samesite="strict", secure=bool(host))
        return response

    async def about(request):
        return JSONResponse({
            "text": {k: {name: pair[i] for name, pair in TEXT.items()} for i, k in enumerate(LANGUAGES)},
            "max_images": MAX_IMAGES,
            "platforms": {name: p.label for name, p in PLATFORMS.items()}, "hosts": HOSTS,
            "browsers": installed(), "window": window.available(),
            "sites": {name: p.login_page for name, p in PLATFORMS.items() if p.login_page},
            "clerk": {"key": clerk.publishable_key, "scripts": clerk.scripts},
            "video_types": sorted(SUFFIXES), "max_upload": MAX_UPLOAD,
        })

    async def show(request):
        return JSONResponse(describe(current(request)))

    async def body(request):
        try:
            data = await request.json()
        except ValueError:
            data = None
        if not isinstance(data, dict) or data.get("language") not in LANGUAGES:
            raise HTTPException(400)
        return data

    def words(data, name, limit):
        value = data.get(name) or ""
        if not isinstance(value, str) or len(value) > limit:
            raise HTTPException(400)
        return value.strip()

    async def upload(request):
        session = current(request, changes=True)
        suffix = "." + request.query_params.get("type", "").lower()
        if suffix not in SUFFIXES:
            raise HTTPException(415)
        session.drop_upload()
        path = Path(uploads.name) / f"{secrets.token_hex(16)}{suffix}"
        size = 0
        try:
            with path.open("wb") as file:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > MAX_UPLOAD:
                        raise HTTPException(413)
                    file.write(chunk)
        except BaseException:
            path.unlink(missing_ok=True)
            raise
        session.upload = path
        return Response(status_code=204)

    async def analyze(request):
        data = await body(request)
        session = current(request, changes=True)
        link, text = words(data, "link", 2000), words(data, "text", 50_000)
        refresh = bool(data.get("refresh")) and bool(session.link)
        if refresh:
            link = session.link
        session.question, session.language = words(data, "question", 2000), data["language"]
        video = session.upload if data.get("video") else None
        session.clear()
        session.link = link or None

        def login(platform):
            return session.logins.get(platform, (None, None))[1] or window.cookies(platform)

        def work(progress):
            try:
                accounts.account(session.user).model()    # without a login, stop before anything is downloaded
                if link:
                    session.record = prepare(link, session.owner, store, progress, refresh, login=login)
                else:
                    session.record = prepare_upload(session.owner, store, video, text, progress)
            finally:
                session.drop_upload()
            answer(session, progress)

        start(session, work, heavy=True)
        return JSONResponse(describe(session), 202)

    async def question(request):
        data = await body(request)
        session = current(request, changes=True)
        if not session.record:
            raise HTTPException(404)
        session.question, session.language = words(data, "question", 2000), data["language"]
        start(session, lambda progress: answer(session, progress), heavy=True)
        session.step = "answering"
        return JSONResponse(describe(session), 202)

    async def use_saved(request):
        session = current(request, changes=True)
        saved = getattr(session.error, "saved", None)
        if not saved:
            raise HTTPException(404)
        session.record = saved
        start(session, lambda progress: answer(session, progress), heavy=True)
        return JSONResponse(describe(session), 202)

    async def delete(request):
        session = current(request, changes=True)
        if session.entry:
            try:
                await asyncio.to_thread(history.delete, session.user, session.entry)
            except InsightsError as error:
                session.error = error
                return JSONResponse(describe(session))
        store.delete_owner(session.owner)
        session.drop_upload()
        session.clear()
        return JSONResponse(describe(session))

    # The user's own Antigravity account, which writes the reports

    def gemini(change, *fields):
        """Run one step on the user's account, then send the whole state."""
        async def run(request):
            values = []
            if request.method == "GET":
                session = current(request)
            else:
                data = await body(request) if fields else {}
                session = current(request, changes=True)
                values = [words(data, name, 4000) for name in fields]
            account = accounts.account(session.user)

            def work():
                getattr(account, change)(*values)
                return describe(session)

            return await result(work)

        return run

    # History. The user always comes from the session, never from the request.

    def entry_id(value):
        if not ID.fullmatch(value):
            raise HTTPException(404)
        return value

    def pages(read, *filters):
        async def page(request):
            session, after = current(request), request.query_params.get("after")
            chosen = [request.path_params.get(name, request.query_params.get(name, "")) for name in filters]
            try:
                items, more = await asyncio.to_thread(read, session.user, after and entry_id(after), *chosen)
            except InsightsError as error:
                raise HTTPException(502) from error
            return JSONResponse({"items": items, "next": more})

        return page

    async def open_past(request):
        session, chosen = current(request, changes=True), entry_id(request.path_params["id"])
        session.clear()

        def work(progress):
            session.record, session.results, session.link = history.open(session.user, chosen, session.owner, store)
            session.entry = chosen

        start(session, work)
        session.step = "opening"
        return JSONResponse(describe(session), 202)

    async def delete_past(request):
        session, chosen = current(request, changes=True), entry_id(request.path_params["id"])
        try:
            await asyncio.to_thread(history.delete, session.user, chosen)
        except InsightsError as error:
            raise HTTPException(502) from error
        if session.entry == chosen:
            store.delete_owner(session.owner)
            session.clear()
        return JSONResponse(describe(session))

    # Friends and labels. Other people are named by friend code; their user IDs never reach the page.

    async def result(work, *values):
        """Run one step and send its result, or a problem the page can show."""
        try:
            return JSONResponse(await asyncio.to_thread(work, *values))
        except InsightsError as error:
            return JSONResponse({"error": {k: problem(error, k) for k in LANGUAGES}}, 422)

    def then_overview(work):
        def run(user, *values):
            work(user, *values)
            return friends.overview(user)

        return run

    def then_shares(work):
        def run(user, entry, code):
            work(user, entry, code)
            return friends.shared_with(user, entry)

        return run

    async def show_labels(request):
        return await result(labels.all, current(request).user)

    async def change_label(request):
        data = await body(request)
        user, entry = current(request, changes=True).user, entry_id(request.path_params["id"])
        change = labels.add if request.method == "PUT" else labels.remove

        def work(label):
            change(user, entry, label)
            return {"entry": labels.on(user, entry), "all": labels.all(user)}

        return await result(work, words(data, "label", 200))

    async def show_friends(request):
        return await result(friends.overview, current(request).user)

    async def set_name(request):
        data = await body(request)
        return await result(then_overview(friends.set_name), current(request, changes=True).user, words(data, "name", 200))

    async def add_friend(request):
        data = await body(request)
        return await result(then_overview(friends.add), current(request, changes=True).user, words(data, "code", 100))

    async def remove_friend(request):
        return await result(then_overview(friends.remove), current(request, changes=True).user, request.path_params["code"])

    async def show_shares(request):
        return await result(friends.shared_with, current(request).user, entry_id(request.path_params["id"]))

    async def change_share(request):
        work = friends.share if request.method == "PUT" else friends.unshare
        return await result(then_shares(work), current(request, changes=True).user,
                              entry_id(request.path_params["id"]), request.path_params["code"])

    async def open_shared(request):
        session, chosen = current(request, changes=True), entry_id(request.path_params["id"])
        session.clear()

        def work(progress):
            sharer, name = friends.sharer(session.user, chosen)
            session.record, session.results, session.link = history.open(sharer, chosen, session.owner, store)
            session.shared_by = name

        start(session, work)
        session.step = "opening"
        return JSONResponse(describe(session), 202)

    # Groups. Members are named by an ID of that group; see insights/groups.py.

    def group_id(request):
        value = request.path_params["group"]
        if not GROUP_ID.fullmatch(value):
            raise HTTPException(404)
        return value

    def is_private(data):
        value = data.get("private", False)          # public unless the author chooses otherwise
        if not isinstance(value, bool):
            raise HTTPException(400)
        return value

    def then_groups(work):
        def run(user, *values):
            work(user, *values)
            return groups.overview(user)

        return run

    def then_group(work):
        def run(user, group, *values):
            work(user, group, *values)
            return groups.show(user, group)

        return run

    async def show_groups(request):
        return await result(groups.overview, current(request).user)

    async def find_groups(request):
        return await result(groups.find, current(request).user, words(request.query_params, "words", 200))

    async def create_group(request):
        data = await body(request)
        user, private = current(request, changes=True).user, is_private(data)
        return await result(lambda name: groups.show(user, groups.create(user, name, private)), words(data, "name", 200))

    async def show_group(request):
        return await result(groups.show, current(request).user, group_id(request))

    async def change_group(request):
        data = await body(request)
        return await result(then_group(groups.change), current(request, changes=True).user, group_id(request),
                            words(data, "name", 200), is_private(data))

    async def delete_group(request):
        return await result(then_groups(groups.delete), current(request, changes=True).user, group_id(request))

    async def join_group(request):
        return await result(then_group(groups.join), current(request, changes=True).user, group_id(request))

    async def leave_group(request):
        return await result(then_groups(groups.leave), current(request, changes=True).user, group_id(request))

    async def invite_member(request):
        data = await body(request)
        return await result(then_group(groups.invite), current(request, changes=True).user, group_id(request),
                            words(data, "code", 100))

    async def remove_member(request):
        return await result(then_group(groups.remove), current(request, changes=True).user, group_id(request),
                            request.path_params["member"])

    async def show_entry_groups(request):
        return await result(groups.shared_in, current(request).user, entry_id(request.path_params["id"]))

    async def change_entry_group(request):
        user, entry = current(request, changes=True).user, entry_id(request.path_params["id"])
        group = group_id(request)

        def work():
            if request.method == "PUT":
                groups.share(user, entry, group, history.new_id())
            else:
                groups.unshare(user, entry, group)
            return groups.shared_in(user, entry)

        return await result(work)

    async def remove_post(request):
        return await result(then_group(groups.remove_post), current(request, changes=True).user, group_id(request),
                            entry_id(request.path_params["id"]))

    async def open_post(request):
        session, group = current(request, changes=True), group_id(request)
        chosen = entry_id(request.path_params["id"])
        session.clear()

        def work(progress):
            sharer, entry, name = groups.sharer(session.user, group, chosen)
            session.record, session.results, session.link = history.open(sharer, entry, session.owner, store)
            if sharer == session.user:
                session.entry = entry
            else:
                session.shared_by = name

        start(session, work)
        session.step = "opening"
        return JSONResponse(describe(session), 202)

    async def save_again(request):
        session = current(request, changes=True)
        if not session.results:
            raise HTTPException(404)
        start(session, lambda progress: save(session, progress))
        session.step = "saving"
        return JSONResponse(describe(session), 202)

    async def connect(request):
        """Read logins from the user's browser. Only this page's button leads here."""
        data = await body(request)
        session = current(request, changes=True)
        browser, platform = words(data, "browser", 20), words(data, "platform", 20)
        possible = [name for name, p in PLATFORMS.items() if p.login_domain]
        if browser not in installed() or (platform and platform not in possible):
            raise HTTPException(400)
        try:
            # May wait here while macOS asks the user for permission.
            found = await asyncio.to_thread(read_logins, browser, [platform] if platform else possible)
        except InsightsError as error:
            return JSONResponse({"error": {k: problem(error, k) for k in LANGUAGES}}, 422)
        session.logins |= {name: (browser, cookies) for name, cookies in found.items()}
        session.seen = time.monotonic()
        return JSONResponse(describe(session))

    async def open_window(request):
        """Open the sign-in window. The page polls until window.platform is empty again."""
        nonlocal window_error, window_task, window_cancelled
        data = await body(request)
        session = current(request, changes=True)
        platform = words(data, "platform", 20)
        if platform not in PLATFORMS or not PLATFORMS[platform].login_page:
            raise HTTPException(400)
        window_error, window_cancelled = None, False
        try:
            await asyncio.to_thread(window.open, platform)
        except InsightsError as error:
            window_error = error
            return JSONResponse(describe(session))

        async def follow():
            nonlocal window_error
            await asyncio.to_thread(window.wait)
            if platform not in window.saved and not window.platform and not window_cancelled:
                window_error = InsightsError("window_not_signed_in")

        window_task = asyncio.create_task(follow())
        return JSONResponse(describe(session))

    async def close_window(request):
        """The user is done, or changed their mind."""
        nonlocal window_cancelled
        session = current(request, changes=True)
        window_cancelled = bool(request.query_params.get("cancel"))
        await asyncio.to_thread(window.close)
        if window_task:
            await window_task
        return JSONResponse(describe(session))

    async def disconnect(request):
        session = current(request, changes=True)
        platform = request.path_params["platform"]
        if platform == "all":
            session.logins.clear()
            await asyncio.to_thread(window.forget_all)
        else:
            session.logins.pop(platform, None)
            if platform in window.saved:
                await asyncio.to_thread(window.forget, platform)
        return JSONResponse(describe(session))

    async def media(request):
        session = current(request, token=False)
        record, name = session.record, request.path_params["name"]
        if not record:
            raise HTTPException(404)
        item = record.find(name)
        file = record.video if name == "video" else item and item.image
        if not file:
            raise HTTPException(404)
        return FileResponse(store.folder(record) / file)

    async def export(request):
        session, index = current(request, token=False), request.path_params["index"]
        if index >= len(session.results):
            raise HTTPException(404)
        kind = request.path_params["kind"]
        make, media_type = {"md": (to_markdown, "text/markdown"), "json": (to_json, "application/json")}.get(kind, (None, None))
        if not make:
            raise HTTPException(404)
        return Response(
            make(session.results[index]), media_type=media_type,
            headers={"Content-Disposition": f'attachment; filename="report-{index + 1}.{kind}"'},
        )

    app = Starlette(
        lifespan=lifespan,
        middleware=[Middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", *([host] if host else [])])],
        routes=[
            Route("/", index),
            Route("/api/about", about),
            Route("/api/sign-in", signed_in(sign_in), methods=["POST"]),
            Route("/api/sign-in", sign_out, methods=["DELETE"]),
            Route("/api/history", signed_in(pages(history.list, "label"))),
            Route("/api/history/{id}/labels", signed_in(change_label), methods=["PUT", "DELETE"]),
            Route("/api/labels", signed_in(show_labels)),
            Route("/api/history/{id}/shares", signed_in(show_shares)),
            Route("/api/history/{id}/shares/{code}", signed_in(change_share), methods=["PUT", "DELETE"]),
            Route("/api/shared", signed_in(pages(history.shared))),
            Route("/api/shared/{id}/open", signed_in(open_shared), methods=["POST"]),
            Route("/api/friends", signed_in(show_friends)),
            Route("/api/friends", signed_in(add_friend), methods=["POST"]),
            Route("/api/friends/name", signed_in(set_name), methods=["PUT"]),
            Route("/api/friends/{code}", signed_in(remove_friend), methods=["DELETE"]),
            Route("/api/groups", signed_in(show_groups)),
            Route("/api/groups", signed_in(create_group), methods=["POST"]),
            Route("/api/groups/find", signed_in(find_groups)),
            Route("/api/groups/{group}", signed_in(show_group)),
            Route("/api/groups/{group}", signed_in(change_group), methods=["PUT"]),
            Route("/api/groups/{group}", signed_in(delete_group), methods=["DELETE"]),
            Route("/api/groups/{group}/members", signed_in(join_group), methods=["POST"]),
            Route("/api/groups/{group}/members", signed_in(leave_group), methods=["DELETE"]),
            Route("/api/groups/{group}/members/{member}", signed_in(remove_member), methods=["DELETE"]),
            Route("/api/groups/{group}/invitations", signed_in(invite_member), methods=["POST"]),
            Route("/api/groups/{group}/posts", signed_in(pages(history.in_group, "group"))),
            Route("/api/groups/{group}/posts/{id}", signed_in(remove_post), methods=["DELETE"]),
            Route("/api/groups/{group}/posts/{id}/open", signed_in(open_post), methods=["POST"]),
            Route("/api/history/{id}/groups", signed_in(show_entry_groups)),
            Route("/api/history/{id}/groups/{group}", signed_in(change_entry_group), methods=["PUT", "DELETE"]),
            Route("/api/history/{id}/open", signed_in(open_past), methods=["POST"]),
            Route("/api/history/{id}", signed_in(delete_past), methods=["DELETE"]),
            Route("/api/gemini", signed_in(gemini("refresh"))),
            Route("/api/gemini", signed_in(gemini("sign_out")), methods=["DELETE"]),
            Route("/api/gemini/limits", signed_in(gemini("refresh_limits"))),
            Route("/api/gemini/sign-in", signed_in(gemini("start_sign_in")), methods=["POST"]),
            Route("/api/gemini/sign-in", signed_in(gemini("finish_sign_in", "code")), methods=["PUT"]),
            Route("/api/gemini/sign-in", signed_in(gemini("cancel_sign_in")), methods=["DELETE"]),
            Route("/api/gemini/model", signed_in(gemini("choose", "model")), methods=["PUT"]),
            Route("/api/save", signed_in(save_again), methods=["POST"]),
            Route("/api/session", signed_in(show)),
            Route("/api/upload", signed_in(upload), methods=["POST"]),
            Route("/api/analyze", signed_in(analyze), methods=["POST"]),
            Route("/api/ask", signed_in(question), methods=["POST"]),
            Route("/api/use-saved", signed_in(use_saved), methods=["POST"]),
            Route("/api/post", signed_in(delete), methods=["DELETE"]),
            Route("/api/logins", signed_in(connect), methods=["POST"]),
            Route("/api/window", signed_in(open_window), methods=["POST"]),
            Route("/api/window", signed_in(close_window), methods=["DELETE"]),
            Route("/api/logins/{platform}", signed_in(disconnect), methods=["DELETE"]),
            Route("/media/{name}", media),
            Route("/export/{index:int}.{kind}", export),
            Mount("/static", StaticFiles(directory=WEB)),
        ],
    )

    async def with_security_headers(scope, receive, send):
        async def send_headers(message):
            if message["type"] == "http.response.start":
                message["headers"] = [*message["headers"], *(
                    (k.lower().encode(), v.encode()) for k, v in security.items())]
            await send(message)

        await app(scope, receive, send_headers if scope["type"] == "http" else send)

    return with_security_headers


def main():
    url = f"http://localhost:{PORT}"
    with socket.socket() as probe:
        if probe.connect_ex(("127.0.0.1", PORT)) == 0:
            sys.exit(f"Another program is already using port {PORT}. If it is this app, open {url},\n"
                     "or press Ctrl+C in the terminal where it is running, then start it again.")
    try:
        keys = load()
        public = keys["INSIGHTS_PUBLIC_URL"]
        host = public_host(public) if public else None
        clerk = Clerk(keys["CLERK_PUBLISHABLE_KEY"], [public] if public else [url, f"http://127.0.0.1:{PORT}"])
        database = D1(keys["R2_ACCOUNT_ID"], keys["D1_DATABASE_ID"], keys["D1_API_TOKEN"])
        history = History(keys["R2_ACCOUNT_ID"], keys["R2_ACCESS_KEY_ID"], keys["R2_SECRET_ACCESS_KEY"], keys["R2_BUCKET"], database)
        history.prepare()
    except MissingSettings as error:
        sys.exit(f"Login and history are not set up. Missing: {error}.\nCopy .env.example to .env and fill it in.")
    except ValueError as error:
        sys.exit(f"Check .env: {error}.")
    except InsightsError as error:
        sys.exit(f"Cloudflare did not accept the connection: {error.__cause__}\n"
                 "Check the R2 and D1 values in .env, and your internet connection.")
    if public:
        describe_as_hosted()
    print(f"Social Media Insights: {public or url}  (Ctrl+C to stop)")
    app = create_app(clerk, history, host=host)
    config = uvicorn.Config(app, host=os.environ.get("INSIGHTS_BIND", "127.0.0.1"), port=PORT, log_level="warning")
    server = uvicorn.Server(config)

    async def run():
        async def open_page():
            while not server.started:
                await asyncio.sleep(0.1)
            webbrowser.open(url)

        opening = None if public else asyncio.create_task(open_page())
        await server.serve()
        if opening:
            opening.cancel()

    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(run())


if __name__ == "__main__":
    main()
