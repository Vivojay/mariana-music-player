"""Private, seekable loopback delivery for the native catalog decoder."""

from __future__ import annotations

import atexit
import re
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from mariana.private_catalog import CatalogError, PrivateCatalog

_RANGE = re.compile(r"bytes=([0-9]{0,20})-([0-9]{0,20})", re.IGNORECASE)


def _byte_range(value: str, size: int) -> tuple[int, int] | None:
    match = _RANGE.fullmatch(value)
    if not match:
        return None
    first, last = match.groups()
    if first:
        start = int(first)
        end = min(int(last), size - 1) if last else size - 1
    elif last and int(last):
        start, end = max(0, size - int(last)), size - 1
    else:
        return None
    return (start, end) if start <= end else None


class CatalogStream:
    """Issue an edition-scoped URL that lasts only for this player process."""

    def __init__(self, store: PrivateCatalog):
        self._store = store
        self._lock = threading.Lock()
        self._closed = threading.Event()
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._paths: dict[tuple[str, str], str] = {}
        self._editions: dict[str, tuple[str, str]] = {}

    def url_for(self, recording_id: str, edition_id: str) -> str:
        self._store.describe(recording_id, edition_id)
        key = (recording_id, edition_id)
        with self._lock:
            if self._closed.is_set():
                raise CatalogError("Catalog playback session is closed.")
            if self._server is None:
                owner = self

                class Handler(BaseHTTPRequestHandler):
                    timeout = 10

                    def do_GET(self) -> None:
                        owner._serve(self, body=True)

                    def do_HEAD(self) -> None:
                        owner._serve(self, body=False)

                    def log_message(self, format, *args) -> None:
                        pass

                server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
                thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.1},
                                          name="mariana-private-catalog", daemon=True)
                try:
                    thread.start()
                except RuntimeError:
                    server.server_close()
                    raise
                self._server, self._thread = server, thread
                atexit.register(self.close)
            path = self._paths.get(key)
            if path is None:
                path = f"/{secrets.token_urlsafe(32)}/audio.wav"
                self._paths[key] = path
                self._editions[path] = key
            return f"http://127.0.0.1:{self._server.server_port}{path}"

    def close(self) -> None:
        with self._lock:
            self._closed.set()
            server, thread = self._server, self._thread
            self._server = self._thread = None
            self._paths.clear()
            self._editions.clear()
        if server is not None and thread is not None:
            atexit.unregister(self.close)
            server.shutdown()
            server.server_close()
            thread.join()

    def _serve(self, request: BaseHTTPRequestHandler, *, body: bool) -> None:
        with self._lock:
            key = self._editions.get(request.path)
            server = self._server
        if (key is None or server is None or
                request.headers.get_all("Host") != [f"127.0.0.1:{server.server_port}"] or
                "Origin" in request.headers or "Sec-Fetch-Mode" in request.headers):
            request.send_error(404)
            return
        try:
            info, handle = self._store.open_audio(*key)
        except CatalogError:
            request.send_error(404)
            return
        with handle:
            size = info.byte_length
            ranges = request.headers.get_all("Range", [])
            span = _byte_range(ranges[0], size) if len(ranges) == 1 else None
            if ranges and span is None:
                request.send_response(416)
                request.send_header("Content-Range", f"bytes */{size}")
                request.send_header("Content-Length", "0")
                request.send_header("Cache-Control", "no-store")
                request.end_headers()
                return
            start, end = span if span is not None else (0, size - 1)
            remaining = end - start + 1
            try:
                handle.seek(start)
                request.send_response(206 if ranges else 200)
                if ranges:
                    request.send_header("Content-Range", f"bytes {start}-{end}/{size}")
                request.send_header("Accept-Ranges", "bytes")
                request.send_header("Content-Type", "audio/wav")
                request.send_header("Content-Length", str(remaining))
                request.send_header("Cache-Control", "no-store")
                request.send_header("Cross-Origin-Resource-Policy", "same-origin")
                request.end_headers()
                if body:
                    while remaining and not self._closed.is_set():
                        chunk = handle.read(min(remaining, 64 * 1024))
                        if not chunk:
                            break
                        request.wfile.write(chunk)
                        remaining -= len(chunk)
            except OSError:
                # A seek or a track change routinely closes the previous decoder connection.
                return
