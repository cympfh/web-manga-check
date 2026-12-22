"""HTTP fetching and HTML encoding detection."""

from __future__ import annotations

import logging
import re
from typing import Mapping

import requests
from charset_normalizer import from_bytes

log = logging.getLogger(__name__)

DEFAULT_TIMEOUT = 30
MAX_BODY_BYTES = 10 * 1024 * 1024
USER_AGENT = "web-manga-check/2.0 (+https://github.com/cympfh/web-manga-check)"
_CHARSET_RE = re.compile(r"charset\s*=\s*['\"]?([^\s;'\"]+)", re.IGNORECASE)
_META_CHARSET_RE = re.compile(
    br"""<meta[^>]+charset\s*=\s*['"]?([a-zA-Z0-9_\-]+)""",
    re.IGNORECASE,
)
_META_HTTP_EQUIV_RE = re.compile(
    br"""<meta[^>]+content\s*=\s*['"][^'"]*charset=([a-zA-Z0-9_\-]+)""",
    re.IGNORECASE,
)
_FALLBACK_ENCODINGS = ("utf-8", "cp932", "shift_jis", "euc-jp", "iso-2022-jp", "latin-1")


class FetchError(Exception):
    """Raised when a remote resource cannot be retrieved."""


def fetch_bytes(
    url: str,
    timeout: float = DEFAULT_TIMEOUT,
    max_bytes: int = MAX_BODY_BYTES,
) -> tuple[bytes, Mapping[str, str]]:
    try:
        response = requests.get(
            url,
            timeout=timeout,
            headers={"User-Agent": USER_AGENT, "Accept": "*/*"},
            allow_redirects=True,
            stream=True,
        )
    except requests.RequestException as exc:
        raise FetchError(f"request failed for {url}: {exc}") from exc

    try:
        if response.status_code >= 400:
            raise FetchError(f"{url} returned HTTP {response.status_code}")

        content_length = response.headers.get("Content-Length")
        if content_length:
            try:
                if int(content_length) > max_bytes:
                    raise FetchError(f"{url} body exceeds {max_bytes} bytes")
            except ValueError:
                pass

        chunks: list[bytes] = []
        total = 0
        for chunk in response.iter_content(chunk_size=64 * 1024):
            if not chunk:
                continue
            total += len(chunk)
            if total > max_bytes:
                raise FetchError(f"{url} body exceeds {max_bytes} bytes")
            chunks.append(chunk)
        return b"".join(chunks), response.headers
    except requests.RequestException as exc:
        raise FetchError(f"request failed for {url}: {exc}") from exc
    finally:
        response.close()


def _charset_from_content_type(content_type: str | None) -> str | None:
    if not content_type:
        return None
    match = _CHARSET_RE.search(content_type)
    if not match:
        return None
    return match.group(1).strip()


def _charset_from_html_meta(content: bytes) -> str | None:
    head = content[:4096]
    for pattern in (_META_CHARSET_RE, _META_HTTP_EQUIV_RE):
        match = pattern.search(head)
        if match:
            try:
                return match.group(1).decode("ascii")
            except UnicodeDecodeError:
                return None
    return None


def _try_decode(content: bytes, encoding: str) -> str | None:
    try:
        return content.decode(encoding)
    except (LookupError, UnicodeDecodeError):
        return None


def decode_html(content: bytes, headers: Mapping[str, str] | None = None) -> str:
    """Decode HTML bytes, replacing the old nkf pipeline."""
    headers = headers or {}
    candidates: list[str] = []

    header_cs = _charset_from_content_type(headers.get("Content-Type") or headers.get("content-type"))
    if header_cs:
        candidates.append(header_cs)

    meta_cs = _charset_from_html_meta(content)
    if meta_cs:
        candidates.append(meta_cs)

    detected = from_bytes(content).best()
    if detected and detected.encoding:
        candidates.append(detected.encoding)

    candidates.extend(_FALLBACK_ENCODINGS)

    seen: set[str] = set()
    for encoding in candidates:
        key = encoding.lower()
        if key in seen:
            continue
        seen.add(key)
        text = _try_decode(content, encoding)
        if text is not None:
            return text

    return content.decode("utf-8", errors="replace")


def fetch_text(url: str, timeout: float = DEFAULT_TIMEOUT) -> str:
    content, headers = fetch_bytes(url, timeout=timeout)
    return decode_html(content, headers)
