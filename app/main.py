import asyncio
import logging
from contextlib import asynccontextmanager
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException

from app.api import api
from app.config import ROOT, settings
from app.db import database, engine
from app.db.schema import BOARD_ID, SCHEMA_REVISION, boards
from app.errors import Problem
from app.realtime import Room, board_socket
from app.sentiment.service import Classifier
from app.services.session import COOKIE, authenticate

log = logging.getLogger(__name__)
templates = Jinja2Templates(directory=ROOT / "templates")


@asynccontextmanager
async def lifespan(app):
    room = app.state.room = Room()
    async with database() as db:
        room.revision = (
            await db.execute(select(boards.c.revision).where(boards.c.id == BOARD_ID))
        ).scalar_one()
    classifier = Classifier(settings.models)
    app.state.classify = classifier.classify
    background = [asyncio.create_task(room.dispatch()), asyncio.create_task(classifier.run())]
    try:
        yield
    finally:
        for task in background:
            task.cancel()
        await asyncio.gather(*background, return_exceptions=True)
        await engine.dispose()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(api)
app.add_api_websocket_route("/ws/board", board_socket)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


def error_reply(request, error):
    body = {"code": error.code, "message": error.message, "requestId": request.state.request_id}
    if error.details is not None:
        body["details"] = error.details
    return JSONResponse(body, status_code=error.status)


class LimitedBody(Exception):
    pass


class RequestBodyLimit:
    def __init__(self, app, max_bytes=8192):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        size = 0

        async def limited_receive():
            nonlocal size
            message = await receive()
            size += len(message.get("body", b""))
            if size > self.max_bytes:
                raise LimitedBody
            return message

        await self.app(scope, limited_receive, send)


app.add_middleware(RequestBodyLimit)


@app.middleware("http")
async def request_metadata(request, call_next):
    started = perf_counter()
    request.state.request_id = uuid4().hex
    response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        f"connect-src 'self' {settings.websocket_origin}; "
        "frame-ancestors 'none'; form-action 'self'; base-uri 'none'"
    )
    if not request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-store"
    if request.url.path.startswith("/api/") or response.status_code >= 500:
        log.info(
            "request_id=%s method=%s route=%s status=%s elapsed_ms=%.1f",
            request.state.request_id,
            request.method,
            getattr(request.scope.get("route"), "path", "-"),
            response.status_code,
            (perf_counter() - started) * 1000,
        )
    return response


@app.exception_handler(Problem)
async def problem_handler(request, error):
    return error_reply(request, error)


@app.exception_handler(RequestValidationError)
@app.exception_handler(LimitedBody)
async def validation_handler(request, error):
    return error_reply(request, Problem(400, "invalid_input", "请求参数无效或超出限制。"))


@app.exception_handler(HTTPException)
async def http_handler(request, error):
    return error_reply(request, Problem(error.status_code, "http_error", "无法处理此请求。"))


@app.exception_handler(SQLAlchemyError)
async def database_handler(request, error):
    log.warning("database_failure request_id=%s kind=%s", request.state.request_id, type(error).__name__)
    return error_reply(request, Problem(503, "database_unavailable", "服务暂不可用，请稍后重试。"))


@app.get("/", include_in_schema=False)
async def index():
    return RedirectResponse("/wall")


@app.get("/login", include_in_schema=False)
async def login_page(request: Request):
    return templates.TemplateResponse(request, "login.html")


@app.get("/wall", include_in_schema=False)
async def wall_page(request: Request):
    try:
        await authenticate(request.cookies.get(COOKIE))
    except Problem:
        return RedirectResponse("/login")
    return templates.TemplateResponse(request, "wall.html")


@app.get("/health/live")
async def live():
    return {"status": "ok"}


@app.get("/health/ready")
async def ready():
    async with database() as db:
        revision = await db.scalar(text("SELECT version_num FROM alembic_version"))
        board = await db.scalar(text("SELECT id FROM boards WHERE id = :id"), {"id": BOARD_ID})
    if revision != SCHEMA_REVISION or board != BOARD_ID:
        raise Problem(503, "migration_pending", "数据库迁移尚未完成。")
    return {"status": "ok"}
