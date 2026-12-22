from web_manga_check.fetch import decode_html


def test_decode_utf8_html() -> None:
    html = "<html><meta charset='utf-8'><p>日本語</p></html>".encode("utf-8")
    assert "日本語" in decode_html(html, {"Content-Type": "text/html; charset=utf-8"})


def test_decode_shift_jis_html() -> None:
    html = "<html><head><meta charset='Shift_JIS'></head><body>日本語</body></html>".encode("cp932")
    text = decode_html(html, {"Content-Type": "text/html"})
    assert "日本語" in text
