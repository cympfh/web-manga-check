"""Run one check cycle and persist updates to rss.xml."""

from __future__ import annotations

import logging
import threading
from pathlib import Path

from web_manga_check.config import Config, Item
from web_manga_check.extract import Extracted, extract_item, render_template
from web_manga_check.feed import FeedItem, load_feed, merge_items, rfc822_now, write_feed
from web_manga_check.fetch import FetchError, fetch_text

log = logging.getLogger(__name__)


def _template_values(item: Item, extracted: Extracted) -> dict[str, str]:
    matched = extracted.matched
    link = extracted.link or item.url
    title = extracted.title or item.name
    return {
        "name": item.name,
        "matched": matched,
        "url": item.url,
        "title": title,
        "link": link,
    }


def extracted_to_feed_items(item: Item, extracted_list: list[Extracted]) -> list[FeedItem]:
    feed_items: list[FeedItem] = []
    now = rfc822_now()
    for extracted in extracted_list:
        values = _template_values(item, extracted)
        link = render_template(item.link_template(), **values).strip() or item.url
        description = render_template(item.description_template(), **values).strip()
        guid = extracted.guid or link
        pub_date = extracted.pub_date or now
        feed_items.append(
            FeedItem(
                title=item.name,
                link=link,
                description=description,
                pub_date=pub_date,
                guid=guid if item.type == "rss" else link,
                source_type=item.type,
            )
        )
    return feed_items


def check_one(item: Item, fetcher=fetch_text) -> list[FeedItem]:
    body = fetcher(item.url)
    extracted = extract_item(item, body)
    if not extracted:
        log.info("%s: no match", item.name)
        return []
    log.info("%s: matched %s", item.name, extracted[0].matched)
    return extracted_to_feed_items(item, extracted)


def run_check(
    config: Config,
    rss_path: str | Path,
    max_items: int = 100,
    lock: threading.Lock | None = None,
    fetcher=fetch_text,
) -> int:
    """Fetch every configured item and merge new entries into rss.xml.

    Returns the number of newly added items. Per-item errors are logged and skipped.
    """
    rss_path = Path(rss_path)
    locker = lock or threading.Lock()
    feed = load_feed(rss_path)
    incoming: list[FeedItem] = []

    for item in config.items:
        log.info("Checking %s %s", item.name, item.url)
        try:
            incoming.extend(check_one(item, fetcher=fetcher))
        except (FetchError, ValueError, KeyError, IndexError, OSError) as exc:
            log.error("%s: %s", item.name, exc)
        except Exception as exc:  # noqa: BLE001 - never crash the check loop
            log.exception("%s: unexpected error: %s", item.name, exc)

    probe = list(feed.items)
    added = 0
    for candidate in incoming:
        trial = merge_items(probe, [candidate], max_items=0)
        if len(trial) > len(probe):
            added += 1
            probe = trial

    feed.items = merge_items(feed.items, incoming, max_items=max_items)
    feed.last_build_date = rfc822_now()
    write_feed(rss_path, feed, lock=locker)
    log.info("Wrote %s (%d items, %d new)", rss_path, len(feed.items), added)
    return added
