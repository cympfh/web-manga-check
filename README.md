# web 漫画の更新自動チェック

設定した Web 漫画の更新を定期チェックし、`rss.xml` として配信します。

Python 3.12+ の標準ライブラリと、`requests` / `beautifulsoup4` / `lxml` だけで動作します。永続化は `rss.xml` のみです。

## Config

`config.toml` の `[[items]]` を編集します。`type` は `rss` / `html` / `json` です。

```toml
[[items]]
type = "rss"
name = "作品名"
url = "https://example.com/rss/series/123"
include = ["https"]
link = "{matched}"

[[items]]
type = "html"
name = "作品名"
url = "https://example.com/comic"
selector = "p.next a"
attr = "href"

[[items]]
type = "json"
name = "作品名"
url = "https://example.com/api.json"
query = ".comic.episodes[0].volume"
link = "https://example.com/comic"
description = "{name}: {matched}"
```

- `include` / `exclude` は部分文字列または正規表現です
- テンプレートでは `{name}` `{matched}` `{url}` `{title}` `{link}` が使えます

## Local

```bash
python3 -m pip install -r requirements.txt
make check   # 1回チェックして rss.xml を更新
make serve   # 起動時にチェックし、以後 CHECK_INTERVAL 秒ごとに更新しながら HTTP 配信
make test
```

CLI:

```bash
python -m web_manga_check check --config config.toml --rss rss.xml
python -m web_manga_check serve --config config.toml --rss rss.xml --port 8091 --interval 600
```

環境変数: `CONFIG_PATH`, `RSS_PATH`, `PORT`, `CHECK_INTERVAL`, `MAX_ITEMS`

配信エンドポイント:

- `GET`/`HEAD` `/`, `/rss`, `/rss.xml` … RSS 2.0 (`application/xml; charset=utf-8`)
- `GET /healthz` … `ok`

## Docker

```bash
docker build -t web-manga-check .
touch rss.xml
docker run --rm -p 127.0.0.1:8091:8091 \
  -v "$PWD/rss.xml:/app/rss.xml" \
  web-manga-check
```

`rss.xml` の単一ファイル bind mount (`-v /host/rss.xml:/app/rss.xml`) と、ディレクトリ mount (`-v /host/dir:/data` と `RSS_PATH=/data/rss.xml`) の両方に対応しています。単一ファイル mount では atomic rename が失敗することがあるため、その場合はロック下で in-place 書き込みにフォールバックします。

`docker compose up --build` でも起動できます。`docker-compose.yml` は `127.0.0.1:8091:8091` で待ち受け、必要なら `172.17.0.1:8091:8091` に切り替えられます。

```bash
curl -sS http://127.0.0.1:8091/healthz
curl -sS http://127.0.0.1:8091/rss.xml
```
