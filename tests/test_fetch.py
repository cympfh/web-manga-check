import pytest

from web_manga_check.fetch import FetchError, decode_html, fetch_bytes


def test_decode_utf8_html() -> None:
    html = "<html><meta charset='utf-8'><p>日本語</p></html>".encode("utf-8")
    assert "日本語" in decode_html(html, {"Content-Type": "text/html; charset=utf-8"})


def test_decode_shift_jis_html() -> None:
    html = "<html><head><meta charset='Shift_JIS'></head><body>日本語</body></html>".encode("cp932")
    text = decode_html(html, {"Content-Type": "text/html"})
    assert "日本語" in text


class _FakeResponse:
    def __init__(self, status_code: int, headers: dict[str, str], chunks: list[bytes]):
        self.status_code = status_code
        self.headers = headers
        self._chunks = chunks
        self.closed = False

    def iter_content(self, chunk_size: int = 1):
        yield from self._chunks

    def close(self) -> None:
        self.closed = True


def test_fetch_bytes_rejects_oversized_content_length(monkeypatch: pytest.MonkeyPatch) -> None:
    response = _FakeResponse(200, {"Content-Length": "11"}, [b"hello world"])
    monkeypatch.setattr("web_manga_check.fetch.requests.get", lambda *a, **k: response)
    with pytest.raises(FetchError, match="exceeds"):
        fetch_bytes("https://example.com", max_bytes=10)
    assert response.closed


def test_fetch_bytes_rejects_oversized_stream(monkeypatch: pytest.MonkeyPatch) -> None:
    response = _FakeResponse(200, {}, [b"12345", b"67890", b"x"])
    monkeypatch.setattr("web_manga_check.fetch.requests.get", lambda *a, **k: response)
    with pytest.raises(FetchError, match="exceeds"):
        fetch_bytes("https://example.com", max_bytes=10)
    assert response.closed
