from pathlib import Path

import pytest

from web_manga_check.config import load_config

# Audited active works remaining in config.toml, in original relative order.
EXPECTED = [
    ("html", "児玉まりあ文学集成", "https://to-ti.in/product/mariakodama"),
    ("rss", "山と食欲と私", "https://kuragebunch.com/rss/series/10834108156628842505"),
    ("rss", "働かないふたり", "https://kuragebunch.com/rss/series/10834108156628842496"),
    ("html", "邪神ちゃんドロップキック", "https://kirapo.jp/meteor/titles/jyashin"),
    ("rss", "邦キチ！ 映子さん", "https://comic-ogyaaa.com/rss/series/3269754496829532985"),
    ("json", "忍者と殺し屋のふたりぐらし", "https://comic-walker.com/api/contents/details/work?workCode=KC_004464_S"),
    ("rss", "みなみけ", "https://comic-days.com/rss/series/13932016480029378697"),
    ("json", "鍋に弾丸を受けながら", "https://comic-walker.com/api/contents/details/work?workCode=KC_003969_S"),
    ("rss", "ヤマノススメ", "https://comic-earthstar.com/rss/series/14079602755508978379"),
    ("html", "ヤニねこ", "https://yanmaga.jp/comics/%E3%83%A4%E3%83%8B%E3%81%AD%E3%81%93?sort=newer"),
    ("html", "ポッピン・ポッピン・ペナルティ", "https://yanmaga.jp/comics/%E3%83%9D%E3%83%83%E3%83%94%E3%83%B3_%E3%83%9D%E3%83%83%E3%83%94%E3%83%B3_%E3%83%9A%E3%83%8A%E3%83%AB%E3%83%86%E3%82%A3?sort=newer"),
]


def test_audited_config_has_exactly_11_active_works(repo_root: Path) -> None:
    config = load_config(repo_root / "config.toml")
    assert len(config.items) == 11
    got = [(item.type, item.name, item.url) for item in config.items]
    assert got == EXPECTED


def test_rss_series_urls_are_typed_rss(repo_root: Path) -> None:
    config = load_config(repo_root / "config.toml")
    rss_items = [item for item in config.items if "/rss/series/" in item.url]
    assert rss_items
    assert all(item.type == "rss" for item in rss_items)
    yama = next(item for item in config.items if item.name == "山と食欲と私")
    assert yama.include == ("https",)
    assert yama.link == "{matched}"


def test_json_and_html_fields_preserved(repo_root: Path) -> None:
    config = load_config(repo_root / "config.toml")
    ninja = next(item for item in config.items if item.name == "忍者と殺し屋のふたりぐらし")
    assert ninja.query == ".latestEpisodes.result[0].title"
    assert ninja.link == "https://comic-walker.com/detail/KC_004464_S"

    mariako = next(item for item in config.items if item.name == "児玉まりあ文学集成")
    assert mariako.selector == "p.next a"
    assert mariako.attr == "href"
    assert mariako.link == "{matched}"

    nabe = next(item for item in config.items if item.name == "鍋に弾丸を受けながら")
    assert nabe.query == ".latestEpisodes.result[0].title"
    assert nabe.link == "https://comic-walker.com/detail/KC_003969_S"

    yanineko = next(item for item in config.items if item.name == "ヤニねこ")
    assert yanineko.selector == "time.mod-episode-date"
    assert "sort=newer" in yanineko.url

    poppin = next(item for item in config.items if item.name == "ポッピン・ポッピン・ペナルティ")
    assert poppin.selector == "time.mod-episode-date"
    assert "sort=newer" in poppin.url


def test_load_config_rejects_unknown_type(tmp_path: Path) -> None:
    path = tmp_path / "bad.toml"
    path.write_text(
        '[[items]]\ntype = "xml"\nname = "x"\nurl = "https://example.com"\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="type must be"):
        load_config(path)


def test_commented_out_work_is_not_active(repo_root: Path) -> None:
    text = (repo_root / "config.toml").read_text(encoding="utf-8")
    assert "ご飯は私を裏切らない" in text
    config = load_config(repo_root / "config.toml")
    assert all(item.name != "ご飯は私を裏切らない" for item in config.items)
