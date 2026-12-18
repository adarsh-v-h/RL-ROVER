import logging
import socket
import threading
import time
from collections.abc import Callable

import uvicorn

from app.clock import steady_clock
from app.controller import Controller
from app.model import Model
from app.model_files import FILES
from app.recorder import Recorder
from app.rover_link import RoverLink
from app.settings import REPO_ROOT, Settings
from app.types import Drop, Image, ModelAnswer, Sent, ShadowAnswer
from app.video_receiver import VideoReceiver
from app.web import create_app

log = logging.getLogger(__name__)

DEFAULT_PORT = 8000
LOOP_INTERVAL_S = 0.02
WEB_START_S = 5.0
WEB_STOP_S = 2.0
LOOP_STOP_S = 1.0
SIGNALS = (("Camera found.", "Camera lost."), ("Rover found.", "Rover lost."))


def _each(*calls: Callable[[], object]) -> None:
    for call in calls:
        try:
            call()
        except Exception:
            log.exception("a part failed")


class Program:
    def __init__(
        self,
        settings: Settings,
        depth=None,
        port: int = DEFAULT_PORT,
        say: Callable[[str], None] = print,
    ) -> None:
        self._settings = settings
        self._depth = depth
        self._port = port
        self._say = say
        now = steady_clock()
        self._now = now
        self.recorder = Recorder(settings, now=now)
        self.controller = Controller(settings, self._on_drop, now=now)
        self.link = RoverLink(settings, self._on_sent, self._on_shadow, self._on_motors, now=now)
        self._video = VideoReceiver(settings.camera_stream_url, self._on_image, now=now)
        self._model: Model | None = None
        self._model_lock = threading.Lock()
        self._newest: Image | None = None
        self._signals = (False, False)
        self._closing = threading.Event()
        self._loop = threading.Thread(target=self._run, name="loop", daemon=True)
        self._socket: socket.socket | None = None
        self._server: uvicorn.Server | None = None
        self._web: threading.Thread | None = None
        self._started = False
        self._stopped = False
        self.url: str | None = None

    def start(self) -> None:
        self._started = True
        try:
            self._socket = socket.create_server(("127.0.0.1", self._port))
            self.url = f"http://127.0.0.1:{self._socket.getsockname()[1]}/"
            if self._depth is None:
                self._check_model_files()
            self.recorder.start()
            self.link.start()
            self._video.start()
            self._loop.start()
            self._start_web()
            if self._depth is None:
                threading.Thread(target=self._load_model, name="model loading", daemon=True).start()
            else:
                self._start_model(self._depth)
        except BaseException:
            self.stop()
            raise

    def stop(self) -> None:
        if not self._started or self._stopped:
            return
        self._stopped = True
        self._closing.set()
        with self._model_lock:
            model = self._model
        parts = [self._stop_loop, self.controller.close, self.link.stop, self._stop_web, self._video.stop]
        if model is not None:
            parts.append(model.stop)
        _each(*parts, self.recorder.stop)

    def _check_model_files(self) -> None:
        folder = REPO_ROOT / self._settings.model_dir
        if not all((folder / name).is_file() for name in FILES):
            raise FileNotFoundError(
                f"The model files are missing in {folder}."
                " Run once, with internet: uv run python -m app.model_files"
            )

    def _load_model(self) -> None:
        try:
            from app.depth import DepthModel

            depth = DepthModel(self._settings)
        except Exception as error:
            self._say(f"The model could not be loaded, so only Manual works: {error}")
            return
        self._start_model(depth)

    def _start_model(self, depth) -> None:
        with self._model_lock:
            if self._closing.is_set():
                return
            model = Model(self._settings, self._on_answer, depth, now=self._now)
            model.start()
            self._model = model
        self._say("Model ready.")

    def _start_web(self) -> None:
        app = create_app(self.controller, lambda: self._newest, lambda: self.recorder.warning)
        config = uvicorn.Config(app, ws_per_message_deflate=False, log_level="warning")
        self._server = uvicorn.Server(config)
        self._web = threading.Thread(
            target=self._server.run, kwargs={"sockets": [self._socket]}, name="web", daemon=True
        )
        self._web.start()
        deadline = time.monotonic() + WEB_START_S
        while not self._server.started:
            if not self._web.is_alive() or time.monotonic() > deadline:
                raise RuntimeError("the web server did not start")
            time.sleep(0.01)

    def _stop_web(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
            self._web.join(WEB_STOP_S)
        if self._socket is not None and not (self._web and self._web.is_alive()):
            self._socket.close()

    def _stop_loop(self) -> None:
        if self._loop.ident is not None:
            self._loop.join(LOOP_STOP_S)

    def _run(self) -> None:
        while not self._closing.wait(LOOP_INTERVAL_S):
            _each(self._round, self._tell_signals)

    def _round(self) -> None:
        self.controller.rover_timeout(self.link.timeout_ms)
        decision = self.controller.decide()
        self.link.send(decision)
        model = self._model
        if model is not None:
            model.active(decision.mode == "auto")

    def _tell_signals(self) -> None:
        state = self.controller.state()
        signals = (state.video_ok, state.rover_ok)
        for was, now_ok, (found, lost) in zip(self._signals, signals, SIGNALS, strict=True):
            if was != now_ok:
                self._say(found if now_ok else lost)
        self._signals = signals

    def _on_image(self, image: Image) -> None:
        model = self._model
        receivers = [lambda: self.recorder.image(image), lambda: self.controller.image(image.received_at)]
        if model is not None:
            receivers.append(lambda: model.image(image))
        _each(*receivers)
        self._newest = image

    def _on_answer(self, answer: ModelAnswer) -> None:
        _each(lambda: self.controller.model(answer), lambda: self.recorder.model(answer))

    def _on_sent(self, sent: Sent) -> None:
        _each(lambda: self.controller.sent(sent), lambda: self.recorder.sent(sent))

    def _on_motors(self, left: int, right: int, by: str) -> None:
        _each(lambda: self.controller.rover_moved(by), lambda: self.recorder.rover_moved(left, right, by))

    def _on_shadow(self, answer: ShadowAnswer) -> None:
        _each(lambda: self.recorder.shadow(answer))

    def _on_drop(self, drop: Drop) -> None:
        _each(lambda: self.recorder.drop(drop))
