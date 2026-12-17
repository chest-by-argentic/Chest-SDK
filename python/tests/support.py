"""What the tests of the calls share: member identifiers, a Chest that
answers what a test says, and a browser that follows a link."""

from __future__ import annotations

import http.client
import http.server
import json
import os
import threading
import unittest.mock
import urllib.parse
from collections.abc import Callable, Iterable, Mapping
from typing import Any


def mid(name: str) -> str:
    return "mbr_" + name + "a" * (26 - len(name))


class Stub:
    """A Chest that answers every call the same: what the client makes of
    an answer, and what it sent. A body given in pieces goes without its
    length, unless the headers say one."""

    def __init__(self, status: int, body: bytes | Callable[[], Iterable[bytes]], headers: Mapping[str, str] | None = None) -> None:
        stub = self
        said = dict(headers or {})
        if isinstance(body, bytes):
            said.setdefault("Content-Length", str(len(body)))
        self.asked: list[tuple[str, str, bytes, str | None]] = []
        self.ended = threading.Event()

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:
                pass

            def _serve(self) -> None:
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                stub.asked.append((self.command, self.path, raw, self.headers.get("Content-Type")))
                self.send_response(status)
                for name, value in said.items():
                    self.send_header(name, value)
                self.end_headers()
                try:
                    for piece in [body] if isinstance(body, bytes) else body():
                        self.wfile.write(piece)
                except OSError:
                    stub.ended.set()

            do_GET = do_POST = do_PUT = do_DELETE = _serve

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.server.block_on_close = False
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        self.patch = unittest.mock.patch.dict(os.environ, {"CHEST_API": f"http://127.0.0.1:{self.server.server_address[1]}"})

    def __enter__(self) -> Stub:
        self.patch.start()
        return self

    def __exit__(self, *args: object) -> None:
        self.patch.stop()
        self.server.shutdown()
        self.server.server_close()


def answering(value: Any, status: int = 200, headers: Mapping[str, str] | None = None) -> Stub:
    """A Chest that answers every call this JSON."""
    return Stub(status, json.dumps(value).encode(), {"Content-Type": "application/json", **(headers or {})})


def browse(method: str, url: str, body: bytes | None = None, headers: Mapping[str, str] | None = None) -> tuple[int, bytes, Mapping[str, str]]:
    """What a browser gets from an address: the status, the body, the headers."""
    where = urllib.parse.urlsplit(url)
    assert where.hostname is not None
    connection = http.client.HTTPConnection(where.hostname, where.port, timeout=10)
    try:
        connection.request(method, where.path, body, dict(headers or {}))
        response = connection.getresponse()
        return response.status, response.read(), dict(response.getheaders())
    finally:
        connection.close()
