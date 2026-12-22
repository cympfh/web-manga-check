import threading
import time
from http.client import HTTPConnection
from pathlib import Path

from web_manga_check.feed import Feed, FeedItem, write_feed
from web_manga_check.server import RssHTTPServer, ensure_rss_file


def _start_server(rss_path: Path) -> tuple[RssHTTPServer, threading.Thread]:
    lock = threading.Lock()
    ensure_rss_file(rss_path, lock)
    httpd = RssHTTPServer(("127.0.0.1", 0), rss_path, lock)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    deadline = time.time() + 2
    while time.time() < deadline:
        if httpd.socket.getsockname()[1]:
            break
        time.sleep(0.01)
    return httpd, thread


def _request(httpd: RssHTTPServer, method: str, path: str) -> tuple[int, dict[str, str], bytes]:
    host, port = httpd.server_address[:2]
    conn = HTTPConnection(host, port, timeout=2)
    conn.request(method, path)
    response = conn.getresponse()
    body = response.read()
    headers = {k.lower(): v for k, v in response.getheaders()}
    status = response.status
    conn.close()
    return status, headers, body


def test_http_endpoints(tmp_path: Path) -> None:
    rss_path = tmp_path / "rss.xml"
    write_feed(
        rss_path,
        Feed(
            items=[
                FeedItem(
                    title="Work",
                    link="https://example.com",
                    description="desc",
                    pub_date="Tue, 22 Dec 2026 00:00:00 +0000",
                )
            ]
        ),
    )
    httpd, thread = _start_server(rss_path)
    try:
        for path in ("/", "/rss", "/rss.xml"):
            status, headers, body = _request(httpd, "GET", path)
            assert status == 200
            assert headers["content-type"] == "application/xml; charset=utf-8"
            assert b"<rss" in body
            assert b"Work" in body

            status, headers, body = _request(httpd, "HEAD", path)
            assert status == 200
            assert headers["content-type"] == "application/xml; charset=utf-8"
            assert body == b""

        status, headers, body = _request(httpd, "GET", "/healthz")
        assert status == 200
        assert body == b"ok\n"

        status, _headers, body = _request(httpd, "GET", "/404")
        assert status == 404
        status, _headers, _body = _request(httpd, "GET", "/nope")
        assert status == 404
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=2)
