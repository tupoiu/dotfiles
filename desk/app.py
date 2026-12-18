"""The HTTP API, and the one page that is a client of it."""

from __future__ import annotations

import asyncio
import base64
import binascii
import re
import traceback
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager, suppress
from dataclasses import asdict
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field, StringConstraints, field_validator

from .cleanhtml import ATTACHMENT_PREFIX
from .domain import MarkKind, PaperPriority, StatusKey
from .notedoc import NoteError
from .papers import MuteDuration
from .service import Desk, NotAllowed, UnknownMark, UnknownPaper, UnknownRevision, UploadedFile
from .statusdoc import StatusDocError

HERE = Path(__file__).parent

_PAGE_CSP = (
    "default-src 'none'; script-src 'self'; img-src 'self'; connect-src 'self'; "
    "style-src 'self' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; "
    "base-uri 'none'; form-action 'none'"
)
# An uploaded SVG opened in its own tab must not run script on desk's origin.
_ATTACHMENT_CSP = "default-src 'none'; style-src 'unsafe-inline'; sandbox"
MAX_TAB_NAME_LENGTH = 64
# A herdr pane id, such as "w7:pF". It becomes an argument to herdr's program, so it's one short
# word that doesn't start like an option.
_PANE_ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9:._-]{0,63}")
# herdr's id for an agent session is the agent's own, in whatever form that agent uses. desk only
# compares it with what herdr reports later, so it's kept as it comes, up to this length.
MAX_AGENT_SESSION_ID_LENGTH = 512
# The longest text Peter can mark at once, and the longest comment on it.
MAX_MARKED_CHARACTERS = 20_000
MAX_MARK_COMMENT_CHARACTERS = 2_000
# How many of the latest events `GET /api/history` lists: when it isn't asked for a number, and at most.
DEFAULT_LATEST_HISTORY_COUNT = 50
MAX_LATEST_HISTORY_COUNT = 10_000


class AttachmentPost(BaseModel):
    filename: str
    data_base64: str


class StatusPost(BaseModel):
    markdown: str
    fragments: dict[str, str] = Field(default_factory=dict)
    attachments: dict[str, AttachmentPost] = Field(default_factory=dict)
    tab_name: str | None = None
    pane_id: str | None = None
    agent_session_id: str | None = None

    @field_validator("agent_session_id")
    @classmethod
    def _an_agent_session_id_or_none(cls, agent_session_id: str | None) -> str | None:
        """Like the pane id, one that can't be an agent session's id is dropped, and the update's
        choices can't be delivered."""
        return agent_session_id if agent_session_id and len(agent_session_id) <= MAX_AGENT_SESSION_ID_LENGTH else None

    @field_validator("pane_id")
    @classmethod
    def _a_pane_id_or_none(cls, pane_id: str | None) -> str | None:
        """Like the tab's name, the pane says where the post came from, and a post doesn't fail
        over it: one that isn't a pane id is dropped, and the update's choices can't be delivered."""
        return pane_id if pane_id is not None and _PANE_ID_PATTERN.fullmatch(pane_id) else None

    @field_validator("tab_name")
    @classmethod
    def _one_short_line(cls, tab_name: str | None) -> str | None:
        """A tab's name is whatever Peter typed in herdr. It's cut to fit, not refused:
        a status update must not fail over where it came from."""
        if tab_name is None:
            return None
        printable = "".join(char if char.isprintable() else " " for char in tab_name)
        return " ".join(printable.split())[:MAX_TAB_NAME_LENGTH].rstrip() or None


class NoteRequest(BaseModel):
    text: str


class PaperRequest(BaseModel):
    paper_id: str


class MuteRequest(PaperRequest):
    duration: MuteDuration


class MinimiseRequest(PaperRequest):
    minimised: bool


class PriorityRequest(PaperRequest):
    priority: PaperPriority


class AutonomergeRequest(BaseModel):
    # Each as GitHub writes it, "owner/repo#123". One to 50 of them.
    prs: list[Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+#[1-9][0-9]*$")]] = Field(
        min_length=1, max_length=50
    )


class ChooseRequest(PaperRequest):
    revision: int  # the revision of the status update on which Peter saw the choice
    label: str  # the choice he pressed
    # The labels of the checkboxes that were ticked when he pressed it. None: as the agent set them.
    ticked: list[str] | None = None


class KickRequest(PaperRequest):
    revision: int  # the revision of the status update that Peter saw when he kicked it


class MarkRequest(PaperRequest):
    revision: int  # the revision of the status update on which Peter selected the text
    kind: MarkKind
    block_index: int | None  # which of its blocks the text is in. None: its lead
    start: int = Field(ge=0)  # where the text starts in that part's text, in characters
    quote: str = Field(min_length=1, max_length=MAX_MARKED_CHARACTERS)  # the text


class MarkIdRequest(BaseModel):
    mark_id: int


class MarkCommentRequest(MarkIdRequest):
    comment: str = Field(max_length=MAX_MARK_COMMENT_CHARACTERS)


def create_app(desk: Desk, pr_refresh_seconds: float | None, allowed_hosts: list[str]) -> FastAPI:
    """`pr_refresh_seconds` None: never fetch pull requests in the background (tests).

    `allowed_hosts` are the Host headers answered, so a page on another site
    that points its own name at 127.0.0.1 can't read the desk. A page on another
    site can't change the desk either: see `refuse_changes_from_another_site`.
    """

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        refresher = asyncio.create_task(_refresh_forever(desk, pr_refresh_seconds)) if pr_refresh_seconds else None
        yield
        if refresher:
            refresher.cancel()
            with suppress(asyncio.CancelledError):
                await refresher

    app = FastAPI(title="desk", lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed_hosts)
    app.middleware("http")(refuse_changes_from_another_site)
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    templates = Jinja2Templates(directory=HERE / "templates")
    templates.env.globals["asset"] = _asset_url
    templates.env.globals["page_build"] = _page_build

    @app.exception_handler(StatusDocError)
    def _bad_status(request: Request, exc: StatusDocError) -> JSONResponse:
        return JSONResponse({"error": str(exc)}, status_code=422)

    @app.exception_handler(NoteError)
    def _bad_note(request: Request, exc: NoteError) -> JSONResponse:
        return JSONResponse({"error": str(exc)}, status_code=422)

    @app.exception_handler(UnknownPaper)
    def _unknown_paper(request: Request, exc: UnknownPaper) -> JSONResponse:
        return JSONResponse({"error": f"desk has no paper {exc}"}, status_code=404)

    @app.exception_handler(UnknownRevision)
    def _unknown_revision(request: Request, exc: UnknownRevision) -> JSONResponse:
        return JSONResponse({"error": str(exc)}, status_code=404)

    @app.exception_handler(UnknownMark)
    def _unknown_mark(request: Request, exc: UnknownMark) -> JSONResponse:
        return JSONResponse({"error": str(exc)}, status_code=404)

    @app.exception_handler(NotAllowed)
    def _not_allowed(request: Request, exc: NotAllowed) -> JSONResponse:
        return JSONResponse({"error": str(exc)}, status_code=409)

    @app.get("/", response_class=HTMLResponse)
    def page(request: Request) -> Any:
        # The page names its script and stylesheet by the time each was built, and the script
        # relies on what's in this page (the icons). A browser that kept the page would bring
        # back an old one with today's script when it restores a tab, so it's told not to keep it.
        headers = {"Content-Security-Policy": _PAGE_CSP, "Cache-Control": "no-store"}
        return templates.TemplateResponse(request, "desk.html", headers=headers)

    @app.get("/api/desk")
    def api_desk() -> Any:
        # An open page compares the header with its own page build, and offers a reload when they differ.
        return JSONResponse(asdict(desk.view()), headers={PAGE_BUILD_HEADER: _page_build()})

    @app.post("/api/look")
    def api_look() -> Any:
        return asdict(desk.look())

    @app.get("/api/history")
    def api_history(latest: int = Query(default=DEFAULT_LATEST_HISTORY_COUNT, ge=0, le=MAX_LATEST_HISTORY_COUNT)) -> Any:
        return asdict(desk.history(latest_count=latest))

    @app.put("/api/status/{agent}/{task}")
    def api_put_status(agent: str, task: str, post: StatusPost, request: Request) -> Any:
        update = desk.post_status(
            post.markdown,
            post.fragments,
            {placeholder: _uploaded(placeholder, a) for placeholder, a in post.attachments.items()},
            expected=StatusKey(agent=agent, task=task),
            tab_name=post.tab_name,
            pane_id=post.pane_id,
            agent_session_id=post.agent_session_id,
        )
        return {
            "agent": update.key.agent,
            "task": update.key.task,
            "revision": update.revision,
            "url": f"{str(request.base_url).rstrip('/')}/#{update.key.paper_id}",
        }

    @app.post("/api/notes")
    def api_write_note(body: NoteRequest) -> Any:
        desk.write_note(body.text)
        return asdict(desk.view())

    @app.put("/api/notes/{note_id}")
    def api_rewrite_note(note_id: str, body: NoteRequest) -> Any:
        desk.rewrite_note(note_id, body.text)
        return asdict(desk.view())

    @app.get(ATTACHMENT_PREFIX + "{attachment_id}")
    def attachment(attachment_id: str) -> Response:
        found = desk.attachment(attachment_id)
        if found is None:
            raise HTTPException(404, "no such attachment")
        headers = {"Content-Security-Policy": _ATTACHMENT_CSP, "X-Content-Type-Options": "nosniff"}
        return Response(found.data, media_type=found.content_type, headers=headers)

    @app.post("/api/papers/mute")
    def api_mute(body: MuteRequest) -> Any:
        desk.mute(body.paper_id, body.duration)
        return asdict(desk.view())

    @app.post("/api/papers/unmute")
    def api_unmute(body: PaperRequest) -> Any:
        desk.unmute(body.paper_id)
        return asdict(desk.view())

    @app.post("/api/papers/minimise")
    def api_minimise(body: MinimiseRequest) -> Any:
        desk.set_minimised(body.paper_id, body.minimised)
        return asdict(desk.view())

    @app.post("/api/papers/priority")
    def api_priority(body: PriorityRequest) -> Any:
        desk.set_priority(body.paper_id, body.priority)
        return asdict(desk.view())

    @app.post("/api/papers/put-away")
    def api_put_away(body: PaperRequest) -> Any:
        desk.put_away(body.paper_id)
        return asdict(desk.view())

    @app.post("/api/papers/take-out")
    def api_take_out(body: PaperRequest) -> Any:
        desk.take_out(body.paper_id)
        return asdict(desk.view())

    @app.post("/api/papers/choose")
    def api_choose(body: ChooseRequest) -> Any:
        # A choice that isn't delivered is in the view, on its paper, not an HTTP error.
        desk.choose(body.paper_id, body.revision, body.label, body.ticked)
        return asdict(desk.view())

    @app.post("/api/papers/kick")
    def api_kick(body: KickRequest) -> Any:
        # A kick that isn't delivered is in the view, on its paper, not an HTTP error.
        desk.kick(body.paper_id, body.revision)
        return asdict(desk.view())

    @app.post("/api/papers/marks")
    def api_mark(body: MarkRequest) -> Any:
        mark_id = desk.mark_text(body.paper_id, body.revision, body.kind, body.block_index, body.start, body.quote)
        return {**asdict(desk.view()), "mark_id": mark_id}

    @app.post("/api/papers/marks/explain")
    def api_ask_to_explain(body: MarkIdRequest) -> Any:
        # Like a choice, a request that isn't delivered is in the view, on its mark, not an HTTP error.
        desk.ask_to_explain(body.mark_id)
        return asdict(desk.view())

    @app.post("/api/papers/marks/comment")
    def api_comment_on_mark(body: MarkCommentRequest) -> Any:
        desk.comment_on_mark(body.mark_id, body.comment)
        return asdict(desk.view())

    @app.post("/api/papers/marks/remove")
    def api_remove_mark(body: MarkIdRequest) -> Any:
        desk.remove_mark(body.mark_id)
        return asdict(desk.view())

    @app.post("/api/reviews/refresh")
    def api_reviews_refresh() -> Any:
        # Not async, so it runs off the event loop: GitHub can take seconds to answer.
        desk.refresh_prs(force=True)
        return asdict(desk.view())

    @app.get("/api/autonomerging")
    def api_autonomerging() -> Any:
        return {"prs": [asdict(pr) for pr in desk.autonomerging_prs()]}

    @app.post("/api/autonomerging/start")
    def api_autonomerging_start(body: AutonomergeRequest) -> Any:
        desk.start_autonomerging([f"pr:{pr}" for pr in body.prs])
        return api_autonomerging()

    @app.post("/api/autonomerging/stop")
    def api_autonomerging_stop(body: AutonomergeRequest) -> Any:
        desk.stop_autonomerging([f"pr:{pr}" for pr in body.prs])
        return api_autonomerging()

    @app.post("/api/undo")
    def api_undo() -> Any:
        desk.undo()
        return asdict(desk.view())

    @app.post("/api/redo")
    def api_redo() -> Any:
        desk.redo()
        return asdict(desk.view())

    # A paper id has "/" and ":" in it, so these two take it as a query parameter.

    @app.get("/api/papers/revisions")
    def api_revisions(paper_id: str) -> Any:
        return {"revisions": [asdict(option) for option in desk.revision_options(paper_id)]}

    @app.get("/api/papers/revision")
    def api_paper_at_revision(paper_id: str, revision: int) -> Any:
        return asdict(desk.paper_at_revision(paper_id, revision))

    @app.get("/healthz", response_class=PlainTextResponse)
    def healthz() -> str:
        return "ok"

    return app


async def refuse_changes_from_another_site(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    """Refuse a request that changes the desk if a page on another site sent it.

    A browser lets any page send a POST to any address, and sends it before it decides whether
    that page may read the answer. It says where the request comes from in `Origin` and
    `Sec-Fetch-Site`. A request with neither isn't from a page: `desk post` and curl send none.
    """
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        origin = request.headers.get("origin")
        fetch_site = request.headers.get("sec-fetch-site")
        from_another_origin = origin is not None and origin != str(request.base_url).rstrip("/")
        if from_another_origin or fetch_site not in {None, "same-origin", "none"}:
            error = "desk only takes changes from its own page, and this request came from another site"
            return JSONResponse({"error": error}, status_code=403)
    return await call_next(request)


async def _refresh_forever(desk: Desk, every_seconds: float) -> None:
    while True:
        try:
            await asyncio.to_thread(desk.refresh_prs)
        except Exception as exc:  # noqa: BLE001 - whatever went wrong, try again next time
            # refresh_prs notes a failed fetch itself. Anything else would end
            # this task for good, and the PRs would go stale with no notice.
            traceback.print_exc()
            desk.note_pr_failure(f"desk couldn't refresh the pull requests ({type(exc).__name__}: {exc})")
        await asyncio.sleep(every_seconds)


def _uploaded(placeholder: str, attachment: AttachmentPost) -> UploadedFile:
    try:
        data = base64.b64decode(attachment.data_base64, validate=True)
    except (binascii.Error, ValueError):
        raise StatusDocError(f"attach: {placeholder} isn't valid base64") from None
    return UploadedFile(filename=attachment.filename, data=data)


PAGE_BUILD_HEADER = "X-Desk-Page-Build"

# What a page is made of: the page, its stylesheet and its script.
_PAGE_FILES = (HERE / "templates" / "desk.html", HERE / "static" / "desk.css", HERE / "static" / "dist" / "desk.js")


def _page_build() -> str:
    """Names the page's files as they are now: it changes when any of them is edited or rebuilt.

    A page that was opened before then draws today's views with its old script and stylesheet.
    """
    stamps = []
    for path in _PAGE_FILES:
        try:
            stamps.append(str(path.stat().st_mtime_ns))
        except OSError:
            stamps.append("")
    return ".".join(stamps)


def _asset_url(path: str) -> str:
    """A /static URL stamped with the file's mtime, so an edit is never served stale."""
    try:
        stamp = int((HERE / "static" / path).stat().st_mtime)
    except OSError:
        return f"/static/{path}"
    return f"/static/{path}?v={stamp}"
