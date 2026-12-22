from pathlib import Path

from web_manga_check.checker import run_check
from web_manga_check.config import Config, Item
from web_manga_check.feed import load_feed
from web_manga_check.fetch import FetchError


RSS_BODY = """<?xml version="1.0"?>
<rss version="2.0"><channel>
<item><title>Ep2</title><link>https://example.com/ep/2</link><guid>g2</guid></item>
<item><title>Ep1</title><link>https://example.com/ep/1</link><guid>g1</guid></item>
</channel></rss>
"""

HTML_BODY = '<html><p class="lastdate">2026-12-22</p></html>'
JSON_BODY = '{"comic":{"episodes":[{"volume":"第3巻"}]}}'


def test_run_check_writes_rss_and_dedups(tmp_path: Path) -> None:
    rss_path = tmp_path / "rss.xml"
    config = Config(
        items=(
            Item(type="rss", name="Series", url="https://example.com/rss", link="{matched}"),
            Item(
                type="html",
                name="HtmlWork",
                url="https://example.com/html",
                selector="p.lastdate",
            ),
            Item(
                type="json",
                name="JsonWork",
                url="https://example.com/api.json",
                query=".comic.episodes[0].volume",
                link="https://example.com/json",
                description="{name}: {matched}",
            ),
        )
    )

    bodies = {
        "https://example.com/rss": RSS_BODY,
        "https://example.com/html": HTML_BODY,
        "https://example.com/api.json": JSON_BODY,
    }

    def fetcher(url: str) -> str:
        return bodies[url]

    added = run_check(config, rss_path, max_items=100, fetcher=fetcher)
    assert added == 3  # 1 latest rss episode + 1 html + 1 json
    feed = load_feed(rss_path)
    assert len(feed.items) == 3
    rss_links = [item.link for item in feed.items if item.title == "Series"]
    assert rss_links == ["https://example.com/ep/2"]

    added_again = run_check(config, rss_path, max_items=100, fetcher=fetcher)
    assert added_again == 0
    assert len(load_feed(rss_path).items) == 3

    bodies["https://example.com/html"] = '<html><p class="lastdate">2026-12-23</p></html>'
    bodies["https://example.com/api.json"] = '{"comic":{"episodes":[{"volume":"第4巻"}]}}'
    added_update = run_check(config, rss_path, max_items=100, fetcher=fetcher)
    assert added_update == 2
    descriptions = [item.description for item in load_feed(rss_path).items]
    assert any("2026-12-23" in d for d in descriptions)
    assert any("第4巻" in d for d in descriptions)


def test_run_check_continues_after_item_errors(tmp_path: Path) -> None:
    rss_path = tmp_path / "rss.xml"
    config = Config(
        items=(
            Item(type="html", name="Broken", url="https://example.com/bad", selector="p.x"),
            Item(type="html", name="Good", url="https://example.com/html", selector="p.lastdate"),
            Item(type="json", name="BadJson", url="https://example.com/bad.json", query=".a", link="https://x"),
        )
    )

    def fetcher(url: str) -> str:
        if url.endswith("/bad"):
            raise FetchError("timeout")
        if url.endswith("bad.json"):
            return "not-json"
        return HTML_BODY

    added = run_check(config, rss_path, fetcher=fetcher)
    assert added == 1
    feed = load_feed(rss_path)
    assert len(feed.items) == 1
    assert feed.items[0].title == "Good"


def _large_rss_feed(count: int = 150) -> str:
    items = "\n".join(
        f"<item><title>Ep{i}</title><link>https://example.com/ep/{i}</link><guid>g{i}</guid></item>"
        for i in range(count, 0, -1)
    )
    return f'<?xml version="1.0"?><rss version="2.0"><channel>{items}</channel></rss>'


def test_run_check_rss_keeps_only_latest_and_does_not_evict_other_works(tmp_path: Path) -> None:
    rss_path = tmp_path / "rss.xml"
    config = Config(
        items=(
            Item(type="rss", name="Series", url="https://example.com/rss", link="{matched}"),
            Item(
                type="html",
                name="HtmlWork",
                url="https://example.com/html",
                selector="p.lastdate",
            ),
        )
    )
    bodies = {
        "https://example.com/rss": _large_rss_feed(150),
        "https://example.com/html": HTML_BODY,
    }

    def fetcher(url: str) -> str:
        return bodies[url]

    added = run_check(config, rss_path, max_items=100, fetcher=fetcher)
    assert added == 2
    feed = load_feed(rss_path)
    assert len(feed.items) == 2
    titles = {item.title for item in feed.items}
    assert titles == {"Series", "HtmlWork"}
    series = next(item for item in feed.items if item.title == "Series")
    assert series.link == "https://example.com/ep/150"

    added_again = run_check(config, rss_path, max_items=100, fetcher=fetcher)
    assert added_again == 0
    feed_again = load_feed(rss_path)
    assert len(feed_again.items) == 2
    assert {item.title for item in feed_again.items} == {"Series", "HtmlWork"}
