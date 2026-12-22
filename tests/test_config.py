from pathlib import Path

import pytest

from web_manga_check.config import load_config

# Exact 30 active works from config.cumin on master, in original order.
EXPECTED = [
    ("html", "児玉まりあ文学集成", "https://to-ti.in/product/mariakodama"),
    ("html", "推しが武道館いってくれたら死ぬ", "http://comic-ryu.jp/_oshi/"),
    ("json", "僕の心のヤバイやつ", "https://mangacross.jp/api/comics/yabai.json"),
    ("json", "潮が舞い子が舞い", "https://mangacross.jp/api/comics/shiomai.json"),
    ("json", "上伊那ぼたん、酔へる姿は百合の花", "https://mangacross.jp/api/comics/kamiinabotan.json"),
    ("json", "隣のお姉さんが好き", "https://mangacross.jp/api/comics/negasuki.json"),
    ("rss", "山と食欲と私", "https://kuragebunch.com/rss/series/10834108156628842505"),
    ("rss", "働かないふたり", "https://kuragebunch.com/rss/series/10834108156628842496"),
    ("html", "邪神ちゃんドロップキック", "https://comic-meteor.jp/jyashin/"),
    ("rss", "邦キチ！ 映子さん", "https://comic-ogyaaa.com/rss/series/3269754496829532985"),
    ("rss", "はなにあらし", "https://www.sunday-webry.com/rss/series/3269754496548915321"),
    ("rss", "ヴァンピアーズ", "https://www.sunday-webry.com/rss/series/3269754496548915366"),
    ("rss", "龍と苺", "https://www.sunday-webry.com/rss/series/3269754496548915247"),
    ("rss", "少年のアビス", "https://tonarinoyj.jp/rss/series/10834108156765668012"),
    ("html", "シメジ シミュレーション", "https://comic-walker.com/contents/detail/KDCW_MF06201465010000_68/"),
    ("html", "安堂鍵乃子の暗号事件簿", "https://comic-walker.com/contents/detail/KDCW_KS02201972010000_68/"),
    ("html", "忍者と殺し屋のふたりぐらし", "https://comic-walker.com/contents/detail/KDCW_AM06202439010000_68/"),
    ("html", "ルーツレポ", "https://nlab.itmedia.co.jp/nl/series/7103/"),
    ("rss", "化物語", "https://pocket.shonenmagazine.com/rss/series/10834108156629369519"),
    ("rss", "恋とゲバルト", "https://comic-days.com/rss/series/3269754496467910066"),
    ("rss", "タコピーの原罪", "https://shonenjumpplus.com/rss/series/3269754496638370183"),
    ("rss", "ハイパーインフレーション", "https://shonenjumpplus.com/rss/series/13933686331749163166"),
    ("rss", "みなみけ", "https://comic-days.com/rss/series/13932016480029378697"),
    ("html", "鍋に弾丸を受けながら", "https://comic.webnewtype.com/contents/nabetama/"),
    ("html", "淫獄団地", "https://seiga.nicovideo.jp/comic/46238"),
    ("json", "ヤマノススメ", "https://www.comic-earthstar.jp/json/contents/detail/yamanosusume.json"),
    ("rss", "チェンソーマン 第二部", "https://shonenjumpplus.com/rss/series/3270375685341574005"),
    ("html", "parlor", "https://ebookjapan.yahoo.co.jp/books/527002/"),
    ("rss", "恋愛代行", "https://shonenjumpplus.com/rss/series/4856001361264520000"),
    ("html", "ヤニねこ", "https://yanmaga.jp/comics/%E3%83%A4%E3%83%8B%E3%81%AD%E3%81%93"),
]


def test_migrated_config_has_exactly_30_active_works(repo_root: Path) -> None:
    config = load_config(repo_root / "config.toml")
    assert len(config.items) == 30
    got = [(item.type, item.name, item.url) for item in config.items]
    assert got == EXPECTED


def test_rss_series_urls_are_typed_rss(repo_root: Path) -> None:
    config = load_config(repo_root / "config.toml")
    rss_items = [item for item in config.items if "/rss/series/" in item.url]
    assert rss_items
    assert all(item.type == "rss" for item in rss_items)
    abyss = next(item for item in config.items if item.name == "少年のアビス")
    assert abyss.include == ("https",)
    assert abyss.exclude == ("13933686331768523255",)
    assert abyss.link == "{matched}"


def test_json_and_html_fields_preserved(repo_root: Path) -> None:
    config = load_config(repo_root / "config.toml")
    yabai = next(item for item in config.items if item.name == "僕の心のヤバイやつ")
    assert yabai.query == ".comic.episodes[0].volume"
    assert yabai.link == "https://mangacross.jp/comics/yabai"
    assert yabai.description == "{name}: https://mangacross.jp/comics/yabai"

    mariako = next(item for item in config.items if item.name == "児玉まりあ文学集成")
    assert mariako.selector == "p.next a"
    assert mariako.attr == "href"

    jigoku = next(item for item in config.items if item.name == "淫獄団地")
    assert jigoku.include == ("更新",)
    assert jigoku.link == "https://seiga.nicovideo.jp/comic/46238"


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
