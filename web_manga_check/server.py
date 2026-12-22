"""HTTP server that publishes rss.xml and a background check scheduler."""

from __future__ import annotations

import logging
import signal
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable
from urllib.parse import urlparse

from web_manga_check.config import Config
from web_manga_check.checker import run_check
from web_manga_check.feed import empty_feed, load_feed, write_feed

log = logging.getLogger(__name__)

RSS_PATHS = {"/", "/rss", "/rss.xml"}
XML_CONTENT_TYPE = "application/xml; charset=utf-8"


class RssHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        rss_path: Path,
        lock: threading.Lock,
    ) -> None:
        super().__init__(server_address, RssRequestHandler)
        self.rss_path = rss_path
        self.rss_lock = lock


class RssRequestHandler(BaseHTTPRequestHandler):
    server: RssHTTPServer

    def log_message(self, format: str, *args) -> None:  # noqa: A003
        log.info("%s - " + format, self.address_string(), *args)

    def _send(self, status: int, body: bytes, content_type: str, head_only: bool) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        if not head_only:
            self.wfile.write(body)

    def _read_rss(self) -> bytes:
        with self.server.rss_lock:
            path = self.server.rss_path
            if not path.exists() or path.stat().st_size == 0:
                return b""
            return path.read_bytes()

    def _handle(self, head_only: bool) -> None:
        path = urlparse(self.path).path
        if path in RSS_PATHS:
            body = self._read_rss()
            if not body:
                from web_manga_check.feed import serialize_feed

                body = serialize_feed(empty_feed())
            self._send(200, body, XML_CONTENT_TYPE, head_only)
            return
        if path == "/healthz":
            self._send(200, b"ok\n", "text/plain; charset=utf-8", head_only)
            return
        self._send(404, b"Not Found\n", "text/plain; charset=utf-8", head_only)

    def do_GET(self) -> None:  # noqa: N802
        self._handle(head_only=False)

    def do_HEAD(self) -> None:  # noqa: N802
        self._handle(head_only=True)


def ensure_rss_file(rss_path: Path, lock: threading.Lock) -> None:
    if rss_path.exists() and rss_path.stat().st_size > 0:
        load_feed(rss_path)
        return
    write_feed(rss_path, empty_feed(), lock=lock)


def scheduler_loop(
    stop: threading.Event,
    config: Config,
    rss_path: Path,
    interval: float,
    max_items: int,
    lock: threading.Lock,
    checker: Callable[..., int] = run_check,
) -> None:
    while not stop.is_set():
        try:
            checker(config, rss_path, max_items=max_items, lock=lock)
        except Exception:  # noqa: BLE001
            log.exception("check cycle failed")
        if stop.wait(interval):
            break


def serve(
    config: Config,
    rss_path: str | Path,
    host: str = "0.0.0.0",
    port: int = 8091,
    interval: float = 600,
    max_items: int = 100,
) -> None:
    rss_path = Path(rss_path)
    lock = threading.Lock()
    stop = threading.Event()

    ensure_rss_file(rss_path, lock)

    httpd = RssHTTPServer((host, port), rss_path, lock)
    worker = threading.Thread(
        target=scheduler_loop,
        name="manga-check-scheduler",
        args=(stop, config, rss_path, interval, max_items, lock),
        daemon=True,
    )
    worker.start()

    def _request_shutdown(signum: int, _frame) -> None:
        log.info("received signal %s, shutting down", signum)
        stop.set()
        threading.Thread(target=httpd.shutdown, name="httpd-shutdown", daemon=True).start()

    signal.signal(signal.SIGTERM, _request_shutdown)
    signal.signal(signal.SIGINT, _request_shutdown)

    log.info("serving rss.xml on http://%s:%s (interval=%ss)", host, port, interval)
    try:
        httpd.serve_forever(poll_interval=0.5)
    finally:
        stop.set()
        httpd.server_close()
        worker.join(timeout=2)
        log.info("server stopped")
