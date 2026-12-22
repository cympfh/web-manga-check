"""Load and validate config.toml."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


VALID_TYPES = frozenset({"rss", "html", "json"})


@dataclass(frozen=True)
class Item:
    type: str
    name: str
    url: str
    query: str = ""
    selector: str = ""
    attr: str = ""
    regex: str = ""
    include: tuple[str, ...] = ()
    exclude: tuple[str, ...] = ()
    link: str = ""
    description: str = ""

    def link_template(self) -> str:
        if self.link:
            return self.link
        if self.type == "rss":
            return "{matched}"
        return "{url}"

    def description_template(self) -> str:
        if self.description:
            return self.description
        return "{name}: {matched}"


@dataclass(frozen=True)
class Config:
    items: tuple[Item, ...] = field(default_factory=tuple)
    path: Path | None = None


def _as_str_tuple(value: Any, field_name: str, item_name: str) -> tuple[str, ...]:
    if value is None:
        return ()
    if isinstance(value, str):
        return (value,)
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        return tuple(value)
    raise ValueError(f"{item_name}: {field_name} must be a string or list of strings")


def _parse_item(raw: dict[str, Any], index: int) -> Item:
    if not isinstance(raw, dict):
        raise ValueError(f"items[{index}] must be a table")

    item_type = str(raw.get("type", "")).strip().lower()
    name = str(raw.get("name", "")).strip()
    url = str(raw.get("url", "")).strip()
    label = name or f"items[{index}]"

    if item_type not in VALID_TYPES:
        raise ValueError(f"{label}: type must be one of rss, html, json")
    if not name:
        raise ValueError(f"items[{index}]: name is required")
    if not url:
        raise ValueError(f"{label}: url is required")

    item = Item(
        type=item_type,
        name=name,
        url=url,
        query=str(raw.get("query", "") or ""),
        selector=str(raw.get("selector", "") or ""),
        attr=str(raw.get("attr", "") or ""),
        regex=str(raw.get("regex", "") or ""),
        include=_as_str_tuple(raw.get("include"), "include", label),
        exclude=_as_str_tuple(raw.get("exclude"), "exclude", label),
        link=str(raw.get("link", "") or ""),
        description=str(raw.get("description", "") or ""),
    )

    if item.type == "html" and not (item.selector or item.regex):
        raise ValueError(f"{label}: html items require selector or regex")
    if item.type == "json" and not item.query:
        raise ValueError(f"{label}: json items require query")
    if item.type == "json" and not item.link:
        raise ValueError(f"{label}: json items require link")
    return item


def load_config(path: str | Path) -> Config:
    config_path = Path(path)
    with config_path.open("rb") as fh:
        data = tomllib.load(fh)

    raw_items = data.get("items", [])
    if not isinstance(raw_items, list):
        raise ValueError("config.toml: [[items]] must be an array of tables")

    items = tuple(_parse_item(raw, i) for i, raw in enumerate(raw_items))
    return Config(items=items, path=config_path)
