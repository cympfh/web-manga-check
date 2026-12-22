"""rss.xml persistence: parse legacy feeds, deduplicate, and write safely."""

from __future__ import annotations

import errno
import logging
import os
import re
import tempfile
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.sax.saxutils import unescape

log = logging.getLogger(__name__)

CHANNEL_TITLE = "web-manga-check"
CHANNEL_LINK = "https://github.com/cympfh/web-manga-check"
CHANNEL_DESCRIPTION = "web manga"
CHANNEL_GENERATOR = "@cympfh"

_ITEM_RE = re.compile(r"<item\b[^>]*>(.*?)</item>", re.IGNORECASE | re.DOTALL)
_TAG_RE = re.compile(
    r"<(title|link|description|pubDate|guid)\b([^>]*)>(.*?)</\1>",
    re.IGNORECASE | re.DOTALL,
)
_FALLBACK_ERRNOS = {errno.EBUSY, errno.EXDEV, errno.EPERM, errno.EACCES}
_XML_ILLEGAL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_DEFAULT_FILE_MODE = 0o644


@dataclass
class FeedItem:
    title: str
    link: str
    description: str
    pub_date: str
    guid: str = ""
    source_type: str = ""

    def __post_init__(self) -> None:
        if not self.guid:
            self.guid = self.link


@dataclass
class Feed:
    items: list[FeedItem] = field(default_factory=list)
    last_build_date: str = ""


def rfc822_now() -> str:
    return format_datetime(datetime.now(timezone.utc))


def empty_feed() -> Feed:
    return Feed(items=[], last_build_date=rfc822_now())


def _text(value: str | None) -> str:
    return unescape((value or "").strip())


def sanitize_xml_text(value: str | None) -> str:
    """Strip XML 1.0 illegal control characters."""
    return _XML_ILLEGAL_RE.sub("", value or "")


def parse_rss_xml(xml_text: str) -> Feed:
    text = (xml_text or "").strip()
    if not text:
        return empty_feed()

    try:
        return _parse_with_elementtree(text)
    except ET.ParseError:
        log.warning("rss.xml is not well-formed XML; falling back to lenient parser")
        return _parse_lenient(text)


def _parse_with_elementtree(xml_text: str) -> Feed:
    root = ET.fromstring(xml_text)
    channel = root.find("channel")
    if channel is None:
        channel = root

    last_build = ""
    last_el = channel.find("lastBuildDate")
    if last_el is not None and last_el.text:
        last_build = last_el.text.strip()

    items: list[FeedItem] = []
    for item_el in channel.findall("item"):
        title = _text(item_el.findtext("title"))
        link = _text(item_el.findtext("link"))
        description = _text(item_el.findtext("description"))
        pub_date = _text(item_el.findtext("pubDate"))
        guid_el = item_el.find("guid")
        guid = _text(guid_el.text if guid_el is not None else "") or link
        items.append(
            FeedItem(
                title=title,
                link=link,
                description=description,
                pub_date=pub_date,
                guid=guid,
            )
        )
    return Feed(items=items, last_build_date=last_build or rfc822_now())


def _parse_lenient(xml_text: str) -> Feed:
    items: list[FeedItem] = []
    for block in _ITEM_RE.findall(xml_text):
        fields: dict[str, str] = {}
        for tag, _attrs, inner in _TAG_RE.findall(block):
            fields[tag.lower()] = _text(re.sub(r"<[^>]+>", "", inner))
        link = fields.get("link", "")
        items.append(
            FeedItem(
                title=fields.get("title", ""),
                link=link,
                description=fields.get("description", ""),
                pub_date=fields.get("pubdate", ""),
                guid=fields.get("guid", "") or link,
            )
        )
    return Feed(items=items, last_build_date=rfc822_now())


def load_feed(path: str | Path) -> Feed:
    rss_path = Path(path)
    if not rss_path.exists():
        return empty_feed()
    try:
        text = rss_path.read_text(encoding="utf-8")
    except OSError as exc:
        log.warning("failed to read %s: %s", rss_path, exc)
        return empty_feed()
    if not text.strip():
        return empty_feed()
    return parse_rss_xml(text)


def serialize_feed(feed: Feed) -> bytes:
    rss = ET.Element("rss", version="2.0")
    channel = ET.SubElement(rss, "channel")
    ET.SubElement(channel, "lastBuildDate").text = sanitize_xml_text(feed.last_build_date or rfc822_now())
    ET.SubElement(channel, "generator").text = CHANNEL_GENERATOR
    ET.SubElement(channel, "title").text = CHANNEL_TITLE
    ET.SubElement(channel, "link").text = CHANNEL_LINK
    ET.SubElement(channel, "description").text = CHANNEL_DESCRIPTION

    for item in feed.items:
        item_el = ET.SubElement(channel, "item")
        ET.SubElement(item_el, "title").text = sanitize_xml_text(item.title)
        ET.SubElement(item_el, "link").text = sanitize_xml_text(item.link)
        guid_el = ET.SubElement(item_el, "guid", isPermaLink="true")
        guid_el.text = sanitize_xml_text(item.guid or item.link)
        ET.SubElement(item_el, "description").text = sanitize_xml_text(item.description)
        ET.SubElement(item_el, "pubDate").text = sanitize_xml_text(item.pub_date)

    ET.indent(rss, space="  ")
    xml = ET.tostring(rss, encoding="utf-8", xml_declaration=True)
    return xml + b"\n"


def _rss_duplicate(existing: list[FeedItem], candidate: FeedItem) -> bool:
    cand_keys = {k for k in (candidate.link, candidate.guid) if k}
    if cand_keys:
        for item in existing:
            existing_keys = {k for k in (item.link, item.guid) if k}
            if cand_keys & existing_keys:
                return True
    for item in existing:
        if item.title == candidate.title and item.description == candidate.description:
            return True
    return False


def _html_json_duplicate(existing: list[FeedItem], candidate: FeedItem) -> bool:
    key = (candidate.title, candidate.link, candidate.description)
    return any((item.title, item.link, item.description) == key for item in existing)


def merge_items(
    existing: list[FeedItem],
    incoming: list[FeedItem],
    max_items: int = 100,
) -> list[FeedItem]:
    merged = list(existing)
    # Incoming is newest-first within a check; prepend so the feed stays newest-first.
    for candidate in reversed(incoming):
        if candidate.source_type == "rss":
            duplicate = _rss_duplicate(merged, candidate)
        else:
            duplicate = _html_json_duplicate(merged, candidate)
        if duplicate:
            continue
        merged.insert(0, candidate)
    if max_items > 0:
        merged = merged[:max_items]
    return merged


def _write_inplace(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "r+b" if path.exists() else "wb") as fh:
        fh.seek(0)
        fh.truncate()
        fh.write(content)
        fh.flush()
        os.fsync(fh.fileno())


def _target_mode(path: Path) -> int:
    if path.exists():
        return path.stat().st_mode & 0o777
    return _DEFAULT_FILE_MODE


def _write_atomic(path: Path, content: bytes) -> None:
    directory = path.parent if str(path.parent) else Path(".")
    directory.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".rss.", suffix=".tmp", dir=str(directory))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(content)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp_path, _target_mode(path))
        os.replace(tmp_path, path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def write_feed(path: str | Path, feed: Feed, lock: threading.Lock | None = None) -> None:
    rss_path = Path(path)
    content = serialize_feed(feed)
    locker = lock or threading.Lock()
    with locker:
        try:
            _write_atomic(rss_path, content)
        except OSError as exc:
            if exc.errno not in _FALLBACK_ERRNOS:
                raise
            log.warning(
                "atomic write of %s failed with errno %s; falling back to in-place write",
                rss_path,
                exc.errno,
            )
            _write_inplace(rss_path, content)
