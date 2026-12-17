import asyncio
import json
import math
import re
from collections.abc import Awaitable, Callable
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.controller import Controller
from app.types import Image

PAGE_DIR = Path(__file__).parent / "page"
STATE_INTERVAL_S = 0.1
IMAGE_INTERVAL_S = 0.01
TAKEN_OVER = 4001
OWN_HOST = re.compile(r"(127\.0\.0\.1|localhost)(:[0-9]+)?")
PAGE_HEADERS = {
    "Content-Security-Policy": "frame-ancestors 'none'",
    "Cache-Control": "no-cache",
}


class _OwnPageOnly:
    """Refuses every request that does not come from this laptop and from our own page."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message).update(PAGE_HEADERS)
            await send(message)

        if scope["type"] == "lifespan" or self._is_own(scope):
            await self._app(scope, receive, send_with_headers)
        else:
            await PlainTextResponse("Forbidden", 403)(scope, receive, send)

    @staticmethod
    def _is_own(scope: Scope) -> bool:
        headers = Headers(scope=scope)
        host = headers.get("host", "")
        if not OWN_HOST.fullmatch(host):
            return False
        return scope["type"] == "http" or headers.getlist("origin") == [f"http://{host}"]


def _is_number(value: object) -> bool:
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def _read(text: str | None) -> object:
    try:
        return json.loads(text) if text is not None else None
    except (ValueError, RecursionError):
        return None


def _obey(controller: Controller, text: str | None) -> str | None:
    """Carries out one message of the page and returns the reason when a mode is refused."""
    match _read(text):
        case {"type": "stop"}:
            controller.press_stop()
        case {"type": "mode", "mode": "manual" | "auto" as mode}:
            return controller.choose_mode(mode)
        case {"type": "drive", "speed": speed, "angle": angle, "presses": presses}:
            if _is_number(speed) and _is_number(angle) and type(presses) is int and presses >= 0:
                controller.person(speed, angle, presses)
    return None


async def _talk(
    socket: WebSocket,
    send_all: Callable[[], Awaitable[None]],
    on_text: Callable[[str | None], Awaitable[None]],
) -> None:
    """Sends and receives side by side until the other side is gone."""

    async def send_until_gone() -> None:
        try:
            await send_all()
        except WebSocketDisconnect:
            pass

    async with asyncio.TaskGroup() as tasks:
        sending = tasks.create_task(send_until_gone())
        while (message := await socket.receive())["type"] != "websocket.disconnect":
            await on_text(message.get("text"))
        sending.cancel()


def create_app(
    controller: Controller,
    newest_image: Callable[[], Image | None],
    warning: Callable[[], str | None],
) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(_OwnPageOnly)
    app.mount("/page", StaticFiles(directory=PAGE_DIR))
    driver: WebSocket | None = None

    @app.get("/")
    async def index() -> FileResponse:
        return FileResponse(PAGE_DIR / "index.html")

    @app.websocket("/ws")
    async def drive(socket: WebSocket) -> None:
        nonlocal driver
        await socket.accept()
        driver = socket

        async def send_states() -> None:
            while driver is socket:
                state = controller.state()
                await socket.send_json(
                    {
                        "type": "state",
                        "mode": state.mode,
                        "reason": state.reason,
                        "video_ok": state.video_ok,
                        "rover_ok": state.rover_ok,
                        "warning": warning(),
                        "speed": state.speed,
                    }
                )
                await asyncio.sleep(STATE_INTERVAL_S)
            await socket.close(TAKEN_OVER)

        async def obey(text: str | None) -> None:
            if driver is not socket:
                return
            refusal = _obey(controller, text)
            if refusal is not None:
                await socket.send_json({"type": "refused", "reason": refusal})

        await _talk(socket, send_states, obey)

    @app.websocket("/video")
    async def video(socket: WebSocket) -> None:
        await socket.accept()

        async def send_images() -> None:
            last = None
            while True:
                image = newest_image()
                if image is not None and image is not last:
                    await socket.send_bytes(image.jpeg)
                    last = image
                await asyncio.sleep(IMAGE_INTERVAL_S)

        async def ignore(_: str | None) -> None:
            pass

        await _talk(socket, send_images, ignore)

    return app
