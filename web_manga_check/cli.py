"""Command-line interface for web-manga-check."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

from web_manga_check.checker import run_check
from web_manga_check.config import load_config
from web_manga_check.server import serve


def _env(name: str, default: str) -> str:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw in (None, ""):
        return default
    return int(raw)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="web_manga_check", description="Check web manga updates and serve RSS")
    parser.add_argument("-v", "--verbose", action="store_true", help="enable debug logging")

    sub = parser.add_subparsers(dest="command", required=True)

    def add_common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--config", default=_env("CONFIG_PATH", "config.toml"), help="path to config.toml")
        p.add_argument("--rss", default=_env("RSS_PATH", "rss.xml"), help="path to rss.xml")
        p.add_argument(
            "--max-items",
            type=int,
            default=_env_int("MAX_ITEMS", 100),
            help="maximum items kept in rss.xml",
        )

    check = sub.add_parser("check", help="run a single check cycle")
    add_common(check)

    serve_p = sub.add_parser("serve", help="serve rss.xml and check periodically")
    add_common(serve_p)
    serve_p.add_argument("--port", type=int, default=_env_int("PORT", 8091), help="HTTP listen port")
    serve_p.add_argument(
        "--interval",
        type=int,
        default=_env_int("CHECK_INTERVAL", 600),
        help="seconds between checks",
    )
    serve_p.add_argument("--host", default=_env("HOST", "0.0.0.0"), help="HTTP listen address")
    return parser


def configure_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    configure_logging(args.verbose)

    config_path = Path(args.config)
    rss_path = Path(args.rss)
    config = load_config(config_path)

    if args.command == "check":
        run_check(config, rss_path, max_items=args.max_items)
        return 0

    if args.command == "serve":
        serve(
            config,
            rss_path,
            host=args.host,
            port=args.port,
            interval=args.interval,
            max_items=args.max_items,
        )
        return 0

    parser.error(f"unknown command: {args.command}")
    return 2


if __name__ == "__main__":
    sys.exit(main())
