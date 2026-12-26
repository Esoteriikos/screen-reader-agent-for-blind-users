"""The page's server. It listens on 127.0.0.1 only and answers only its own page.

Playwright belongs to the thread that started it, so everything that touches the
session runs on one worker thread, one request after another.
"""

from __future__ import annotations

import json
import os
import pathlib
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from sra.ui.session import FIRST_TASK, Moved, Session

HOST = "127.0.0.1"
MAX_BODY = 20_000
MAX_WORDS = 2_000  # characters in one utterance
_HERE = pathlib.Path(__file__).parent
FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}
# Nothing from outside, nothing inline, and no other site may put this page in a frame.
POLICY = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows this option would let two programs share the port.
    allow_reuse_address = os.name != "nt"

    def __init__(self, session: Session, port: int = 0) -> None:
        # First, because a port that is taken closes the server again from inside this call.
        self.session = session
        self._worker = ThreadPoolExecutor(max_workers=1)
        super().__init__((HOST, port), _Handler)

    @property
    def address(self) -> str:
        return f"http://{HOST}:{self.server_port}/"

    def on_session(self, work: Callable[[Session], Any]) -> Any:
        return self._worker.submit(work, self.session).result()

    def server_close(self) -> None:
        super().server_close()
        self._worker.submit(self.session.close).result()
        self._worker.shutdown()


def _first_state(session: Session) -> dict[str, Any]:
    if session.turn == 0:
        has_first = any(t.id == FIRST_TASK for t in session.tasks)
        session.start(task=FIRST_TASK) if has_first else session.start(page=session.pages[0])
    return session.state()


def _act(session: Session, path: str, body: dict[str, Any]) -> dict[str, Any]:
    if path == "/api/start":
        session.start(task=body.get("task"), page=body.get("page"))
    elif path == "/api/say":
        session.say(str(body["words"])[:MAX_WORDS], body["turn"])
    else:
        session.step(body["turn"])
    return session.state()


class _Handler(BaseHTTPRequestHandler):
    server: Server
    timeout = 30

    def log_message(self, *args: object) -> None:
        pass

    def _send(self, status: int, kind: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", POLICY)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, data: dict[str, Any]) -> None:
        self._send(status, "application/json", json.dumps(data).encode())

    def _own_page(self) -> bool:
        """Refuse other names for this address, so another site cannot read or speak here."""
        port = self.server.server_port
        own = {f"{HOST}:{port}", f"localhost:{port}"}
        origin = self.headers.get("Origin")
        ok = self.headers.get("Host") in own and (
            origin is None or origin.removeprefix("http://") in own
        )
        if not ok:
            self._json(403, {"error": "Only this page may use this address."})
        return ok

    def do_GET(self) -> None:
        if not self._own_page():
            return
        path = self.path.split("?")[0]
        if path in FILES:
            name, kind = FILES[path]
            self._send(200, kind, (_HERE / name).read_bytes())
        elif path == "/api/state":
            self._answer(_first_state)
        elif path.startswith("/page/"):
            picture = self.server.on_session(lambda s: s.picture)
            if picture:
                self._send(200, "image/png", picture.png)
            else:
                self._json(404, {"error": "There is no picture."})
        else:
            self._json(404, {"error": "There is nothing here."})

    def do_POST(self) -> None:
        if not self._own_page():
            return
        if self.headers.get("Content-Type") != "application/json":
            self._json(415, {"error": "Send JSON."})
            return
        if self.path not in {"/api/start", "/api/say", "/api/step"}:
            self._json(404, {"error": "There is nothing here."})
            return
        try:
            size = int(self.headers.get("Content-Length") or 0)
            if not 0 < size <= MAX_BODY:
                raise ValueError
            body = json.loads(self.rfile.read(size))
            if not isinstance(body, dict):
                raise ValueError
        except ValueError:
            self._json(400, {"error": "That request could not be read."})
            return
        self._answer(lambda s: _act(s, self.path, body))

    def _answer(self, work: Callable[[Session], dict[str, Any]]) -> None:
        try:
            self._json(200, self.server.on_session(work))
        except Moved:
            state = self.server.on_session(lambda s: s.state())
            error = (
                "The conversation had moved on, so nothing was said. Hear the last answer first."
            )
            self._json(409, {"error": error, "state": state})
        except KeyError as exc:
            self._json(400, {"error": f"Missing or unknown: {exc.args[0]}."})
