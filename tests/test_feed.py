import errno
import os
import threading
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from web_manga_check.feed import (
    Feed,
    FeedItem,
    empty_feed,
    load_feed,
    merge_items,
    parse_rss_xml,
    sanitize_xml_text,
    serialize_feed,
    write_feed,
)

LEGACY_RSS = """<rss version="2.0">
  <channel>
    <lastBuildDate>Tue, 22 Dec 2026 00:00:00 +0000</lastBuildDate>
    <generator>@cympfh</generator>
    <title>web-manga-check</title>
    <link>https://github.com/cympfh/web-manga-check</link>
    <description>web manga</description>
    <item>
      <title>山と食欲と私</title>
      <link>https://kuragebunch.com/episode/1</link>
      <guid isPermaLink="true">https://kuragebunch.com/episode/1</guid>
      <description>山と食欲と私: https://kuragebunch.com/episode/1</description>
      <pubDate>Tue, 22 Dec 2026 00:00:00 +0000</pubDate>
    </item>
    <item>
      <title>僕の心のヤバイやつ</title>
      <link>https://mangacross.jp/comics/yabai</link>
      <guid isPermaLink="true">https://mangacross.jp/comics/yabai</guid>
      <description>僕の心のヤバイやつ: https://mangacross.jp/comics/yabai</description>
      <pubDate>Mon, 21 Dec 2026 00:00:00 +0000</pubDate>
    </item>
  </channel>
</rss>
"""


def test_parse_legacy_rss_xml() -> None:
    feed = parse_rss_xml(LEGACY_RSS)
    assert len(feed.items) == 2
    assert feed.items[0].title == "山と食欲と私"
    assert feed.items[0].link == "https://kuragebunch.com/episode/1"
    assert feed.items[0].guid == "https://kuragebunch.com/episode/1"
    assert feed.items[1].description.startswith("僕の心のヤバイやつ")


def test_missing_or_empty_rss_initializes_empty_feed(tmp_path: Path) -> None:
    missing = tmp_path / "missing.xml"
    feed = load_feed(missing)
    assert feed.items == []

    empty = tmp_path / "empty.xml"
    empty.write_text("", encoding="utf-8")
    assert load_feed(empty).items == []

    xml = serialize_feed(empty_feed())
    root = ET.fromstring(xml)
    assert root.tag == "rss"
    assert root.find("channel/title").text == "web-manga-check"


def test_rss_dedup_by_link_or_guid() -> None:
    existing = [
        FeedItem(
            title="山と食欲と私",
            link="https://example.com/ep/1",
            description="old",
            pub_date="d1",
            guid="https://example.com/ep/1",
            source_type="rss",
        )
    ]
    incoming = [
        FeedItem(
            title="山と食欲と私",
            link="https://example.com/ep/1",
            description="changed description should still dedup by link",
            pub_date="d2",
            guid="https://example.com/ep/1",
            source_type="rss",
        ),
        FeedItem(
            title="山と食欲と私",
            link="https://example.com/ep/2",
            description="new episode",
            pub_date="d3",
            guid="guid-2",
            source_type="rss",
        ),
    ]
    merged = merge_items(existing, incoming, max_items=100)
    links = [item.link for item in merged]
    assert links == ["https://example.com/ep/2", "https://example.com/ep/1"]


def test_rss_fallback_dedup_title_description() -> None:
    existing = [
        FeedItem(title="Work", link="", description="same", pub_date="d", guid="", source_type="rss")
    ]
    incoming = [
        FeedItem(title="Work", link="", description="same", pub_date="d2", guid="", source_type="rss")
    ]
    merged = merge_items(existing, incoming)
    assert len(merged) == 1


def test_html_json_dedup_uses_title_link_description() -> None:
    existing = [
        FeedItem(
            title="僕の心のヤバイやつ",
            link="https://mangacross.jp/comics/yabai",
            description="僕の心のヤバイやつ: https://mangacross.jp/comics/yabai",
            pub_date="d1",
            source_type="json",
        )
    ]
    same = FeedItem(
        title="僕の心のヤバイやつ",
        link="https://mangacross.jp/comics/yabai",
        description="僕の心のヤバイやつ: https://mangacross.jp/comics/yabai",
        pub_date="d2",
        source_type="json",
    )
    newer_chapter = FeedItem(
        title="僕の心のヤバイやつ",
        link="https://mangacross.jp/comics/yabai",
        description="僕の心のヤバイやつ: 第13巻",
        pub_date="d3",
        source_type="json",
    )
    merged_same = merge_items(existing, [same])
    assert len(merged_same) == 1

    merged_new = merge_items(existing, [newer_chapter])
    assert len(merged_new) == 2
    assert merged_new[0].description.endswith("第13巻")


def test_max_items_truncation() -> None:
    existing = [
        FeedItem(title=f"old-{i}", link=f"https://e/{i}", description="d", pub_date="d")
        for i in range(5)
    ]
    incoming = [
        FeedItem(
            title=f"new-{i}",
            link=f"https://n/{i}",
            description="d",
            pub_date="d",
            source_type="html",
        )
        for i in range(3)
    ]
    merged = merge_items(existing, incoming, max_items=4)
    assert len(merged) == 4
    assert merged[0].title == "new-0"


def test_xml_escaping_roundtrip() -> None:
    feed = Feed(
        items=[
            FeedItem(
                title='A & B <C> "D"',
                link="https://example.com/?q=1&x=2",
                description="foo <bar> & baz",
                pub_date="Tue, 22 Dec 2026 00:00:00 +0000",
            )
        ]
    )
    xml = serialize_feed(feed)
    assert b"&amp;" in xml
    assert b"&lt;C&gt;" in xml
    parsed = parse_rss_xml(xml.decode("utf-8"))
    assert parsed.items[0].title == 'A & B <C> "D"'
    assert parsed.items[0].description == "foo <bar> & baz"
    assert parsed.items[0].link == "https://example.com/?q=1&x=2"


def test_xml_control_characters_are_stripped() -> None:
    dirty = "ok\x00\x08\x0b\x0c\x0e\x1fend"
    assert sanitize_xml_text(dirty) == "okend"
    feed = Feed(
        items=[
            FeedItem(
                title="Title\x00X",
                link="https://example.com/\x08ep",
                description="desc\x0b\x0c\x1f",
                pub_date="Tue, 22 Dec 2026 00:00:00 +0000",
                guid="guid\x0e1",
            )
        ]
    )
    xml = serialize_feed(feed)
    parsed_xml = ET.fromstring(xml)
    assert parsed_xml.find("channel/item/title").text == "TitleX"
    assert parsed_xml.find("channel/item/link").text == "https://example.com/ep"
    assert parsed_xml.find("channel/item/description").text == "desc"
    assert parsed_xml.find("channel/item/guid").text == "guid1"
    # Round-trip parse must succeed; illegal controls would make ElementTree fail.
    parsed = parse_rss_xml(xml.decode("utf-8"))
    assert parsed.items[0].title == "TitleX"


def test_atomic_write_sets_readable_permissions(tmp_path: Path) -> None:
    rss_path = tmp_path / "rss.xml"
    feed = Feed(
        items=[
            FeedItem(title="Work", link="https://example.com", description="desc", pub_date="d")
        ]
    )
    write_feed(rss_path, feed)
    assert rss_path.stat().st_mode & 0o777 == 0o644

    rss_path.chmod(0o664)
    feed.items[0].description = "again"
    write_feed(rss_path, feed)
    assert rss_path.stat().st_mode & 0o777 == 0o664


def test_lenient_parser_for_unescaped_legacy_content() -> None:
    raw = """<rss version="2.0">
  <channel>
    <item>
      <title>A & B</title>
      <link>https://example.com</link>
      <guid isPermaLink="true">https://example.com</guid>
      <description>x < y</description>
      <pubDate>Tue, 22 Dec 2026 00:00:00 +0000</pubDate>
    </item>
  </channel>
</rss>
"""
    feed = parse_rss_xml(raw)
    assert len(feed.items) == 1
    assert feed.items[0].title == "A & B"


def test_atomic_write_and_ebusy_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rss_path = tmp_path / "rss.xml"
    feed = Feed(
        items=[
            FeedItem(
                title="Work",
                link="https://example.com",
                description="desc",
                pub_date="Tue, 22 Dec 2026 00:00:00 +0000",
            )
        ]
    )
    write_feed(rss_path, feed)
    assert rss_path.exists()
    assert b"web-manga-check" in rss_path.read_bytes()

    def boom(src, dst):
        raise OSError(errno.EBUSY, "Device or resource busy")

    monkeypatch.setattr(os, "replace", boom)
    feed.items[0].description = "updated in place"
    write_feed(rss_path, feed, lock=threading.Lock())
    text = rss_path.read_text(encoding="utf-8")
    assert "updated in place" in text
    parsed = parse_rss_xml(text)
    assert parsed.items[0].description == "updated in place"


def test_tempfile_eacces_falls_back(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    rss_path = tmp_path / "rss.xml"
    rss_path.write_text("old", encoding="utf-8")

    def boom(*_args, **_kwargs):
        raise OSError(errno.EACCES, "Permission denied")

    monkeypatch.setattr("web_manga_check.feed._write_atomic", boom)
    feed = Feed(
        items=[
            FeedItem(title="Work", link="https://example.com", description="fallback", pub_date="d")
        ]
    )
    write_feed(rss_path, feed)
    assert "fallback" in rss_path.read_text(encoding="utf-8")
