from web_manga_check.config import Item
from web_manga_check.extract import (
    apply_filters,
    extract_html,
    extract_json,
    extract_rss,
    json_path,
    render_template,
)

RSS_SAMPLE = """<?xml version="1.0"?>
<rss version="2.0">
  <channel>
    <title>series</title>
    <item>
      <title>第2話</title>
      <link>https://example.com/ep/2</link>
      <guid>https://example.com/ep/2</guid>
      <pubDate>Tue, 22 Dec 2026 00:00:00 +0000</pubDate>
      <description>second</description>
    </item>
    <item>
      <title>第1話 extra</title>
      <link>https://example.com/ep/1</link>
      <guid>guid-1</guid>
      <pubDate>Mon, 21 Dec 2026 00:00:00 +0000</pubDate>
      <description>first</description>
    </item>
    <item>
      <title>skip me</title>
      <link>https://example.com/skip/13933686331768523255</link>
      <guid>skip</guid>
    </item>
  </channel>
</rss>
"""

ATOM_SAMPLE = """<?xml version="1.0"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <title>Atom Episode</title>
    <link href="https://example.com/atom/1"/>
    <id>urn:atom:1</id>
    <updated>2026-12-22T00:00:00Z</updated>
    <summary>hello</summary>
  </entry>
</feed>
"""


def test_extract_rss_items_and_fields() -> None:
    item = Item(type="rss", name="Series", url="https://example.com/rss")
    entries = extract_rss(item, RSS_SAMPLE)
    assert len(entries) == 1
    assert entries[0].title == "第2話"
    assert entries[0].link == "https://example.com/ep/2"
    assert entries[0].guid == "https://example.com/ep/2"
    assert entries[0].pub_date.startswith("Tue, 22 Dec 2026")
    assert entries[0].matched == "https://example.com/ep/2"


def test_extract_atom_entry() -> None:
    item = Item(type="rss", name="Atom", url="https://example.com/atom")
    entries = extract_rss(item, ATOM_SAMPLE)
    assert len(entries) == 1
    assert entries[0].title == "Atom Episode"
    assert entries[0].link == "https://example.com/atom/1"
    assert entries[0].guid == "urn:atom:1"
    assert entries[0].pub_date == "2026-12-22T00:00:00Z"


def test_rss_include_exclude_filters() -> None:
    item = Item(
        type="rss",
        name="Series",
        url="https://example.com/rss",
        include=("https",),
        exclude=("13933686331768523255",),
    )
    entries = extract_rss(item, RSS_SAMPLE)
    links = [e.link for e in entries]
    assert links == ["https://example.com/ep/2"]


def test_html_selector_text_and_attr() -> None:
    html = """
    <html><body>
      <p class="next"><a href="/ep/31">next</a></p>
      <p class="lastdate">2026-12-01</p>
    </body></html>
    """
    href_item = Item(
        type="html",
        name="Work",
        url="https://example.com/work",
        selector="p.next a",
        attr="href",
    )
    text_item = Item(
        type="html",
        name="Work",
        url="https://example.com/work",
        selector="p.lastdate",
    )
    assert extract_html(href_item, html)[0].matched == "/ep/31"
    assert extract_html(text_item, html)[0].matched == "2026-12-01"


def test_html_regex_and_include_exclude() -> None:
    html = "<div class='meta_info'>更新日 2026/12/01</div><div class='meta_info'>作者 foo</div>"
    item = Item(
        type="html",
        name="Work",
        url="https://example.com",
        regex=r"<div class='meta_info'>(.*?)</div>",
        include=("更新",),
        exclude=("foo",),
    )
    matched = extract_html(item, html)
    assert len(matched) == 1
    assert matched[0].matched == "更新日 2026/12/01"


def test_html_include_filters_selector_matches() -> None:
    html = "<div class='meta_info'>作者 foo</div><div class='meta_info'>12月更新</div>"
    item = Item(
        type="html",
        name="淫獄団地",
        url="https://example.com",
        selector="div.meta_info",
        include=("更新",),
    )
    assert extract_html(item, html)[0].matched == "12月更新"


def test_json_query_and_filters() -> None:
    payload = """
    {"comic": {"episodes": [{"volume": "第12巻"}, {"volume": "第11巻"}]},
     "episodes": [{"comic_episode_title": "第8階段"}]}
    """
    item = Item(
        type="json",
        name="ヤバイ",
        url="https://example.com/api.json",
        query=".comic.episodes[0].volume",
        link="https://example.com/comic",
    )
    assert extract_json(item, payload)[0].matched == "第12巻"

    item2 = Item(
        type="json",
        name="山",
        url="https://example.com/api.json",
        query=".episodes[0].comic_episode_title",
        link="https://example.com/comic",
        include=("階段",),
    )
    assert extract_json(item2, payload)[0].matched == "第8階段"

    item3 = Item(
        type="json",
        name="山",
        url="https://example.com/api.json",
        query=".episodes[0].comic_episode_title",
        link="https://example.com/comic",
        exclude=("階段",),
    )
    assert extract_json(item3, payload) == []


def test_json_path_helper() -> None:
    data = {"comic": {"episodes": [{"volume": 3}]}}
    assert json_path(data, ".comic.episodes[0].volume") == 3


def test_templates() -> None:
    rendered = render_template(
        "{name}: {matched} {url}",
        name="作品",
        matched="第2話",
        url="https://example.com",
    )
    assert rendered == "作品: 第2話 https://example.com"


def test_extract_rss_returns_only_latest_matching_entry() -> None:
    items = "\n".join(
        f"<item><title>Ep{i}</title><link>https://example.com/ep/{i}</link><guid>g{i}</guid></item>"
        for i in range(150, 0, -1)
    )
    feed = f'<?xml version="1.0"?><rss version="2.0"><channel>{items}</channel></rss>'
    item = Item(type="rss", name="Series", url="https://example.com/rss")
    entries = extract_rss(item, feed)
    assert len(entries) == 1
    assert entries[0].link == "https://example.com/ep/150"
    assert entries[0].title == "Ep150"


def test_apply_filters_regex_and_substring() -> None:
    values = ["https://a.example", "http://b.example", "skip-123"]
    assert apply_filters(values, ["https"], []) == ["https://a.example"]
    assert apply_filters(values, [], [r"skip-\d+"]) == ["https://a.example", "http://b.example"]
