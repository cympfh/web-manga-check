FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CONFIG_PATH=/app/config.toml \
    RSS_PATH=/app/rss.xml \
    PORT=8091 \
    CHECK_INTERVAL=600 \
    MAX_ITEMS=100

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY web_manga_check ./web_manga_check
COPY config.toml .

EXPOSE 8091

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8091/healthz', timeout=3).read()"

CMD ["python", "-m", "web_manga_check", "serve"]
