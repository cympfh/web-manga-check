"""Extract update markers from RSS/Atom, HTML, and JSON sources."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Any, Iterable
from xml.etree import ElementTree as ET

from bs4 import BeautifulSoup

from web_manga_check.config import Item

log = logging.getLogger(__name__)

_JSON_TOKEN_RE = re.compile(r"\.([A-Za-z0-9_]+)|\[(\d+)\]")


@dataclass(frozen=True)
class Extracted:
    matched: str
    title: str = ""
    link: str = ""
    guid: str = ""
    pub_date: str = ""
    description: str = ""


def render_template(template: str, **values: str) -> str:
    rendered = template
    for key, value in values.items():
        rendered = rendered.replace("{" + key + "}", value)
    return rendered


def _pattern_matches(pattern: str, text: str) -> bool:
    try:
        return re.search(pattern, text) is not None
    except re.error:
        return pattern in text


def apply_filters(values: Iterable[str], include: Iterable[str], exclude: Iterable[str]) -> list[str]:
    include = tuple(include)
    exclude = tuple(exclude)
    kept: list[str] = []
    for value in values:
        if include and not all(_pattern_matches(pat, value) for pat in include):
            continue
        if exclude and any(_pattern_matches(pat, value) for pat in exclude):
            continue
        kept.append(value)
    return kept


def _local_tag(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[-1]
    return tag


def _child_text(element: ET.Element, names: tuple[str, ...]) -> str:
    wanted = {n.lower() for n in names}
    for child in list(element):
        if _local_tag(child.tag).lower() in wanted:
            text = "".join(child.itertext()).strip()
            if text:
                return text
            href = child.attrib.get("href") or child.attrib.get("{http://www.w3.org/1999/xlink}href")
            if href:
                return href.strip()
    return ""


def _entry_link(element: ET.Element) -> str:
    link = _child_text(element, ("link",))
    if link:
        return link
    fallback = ""
    for child in list(element):
        if _local_tag(child.tag).lower() != "link":
            continue
        rel = (child.attrib.get("rel") or "alternate").lower()
        href = (child.attrib.get("href") or "").strip()
        if href and rel in {"alternate", ""}:
            return href
        if href and not fallback:
            fallback = href
    return fallback


def parse_feed(xml_text: str) -> list[Extracted]:
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise ValueError(f"malformed feed XML: {exc}") from exc

    results: list[Extracted] = []
    for element in root.iter():
        tag = _local_tag(element.tag).lower()
        if tag not in {"item", "entry"}:
            continue
        title = _child_text(element, ("title",))
        link = _entry_link(element)
        guid = _child_text(element, ("guid", "id")) or link
        pub_date = _child_text(element, ("pubDate", "updated", "published", "date"))
        description = _child_text(element, ("description", "summary", "content"))
        matched = link or guid or title
        if not matched:
            continue
        results.append(
            Extracted(
                matched=matched,
                title=title,
                link=link or guid,
                guid=guid,
                pub_date=pub_date,
                description=description,
            )
        )
    return results


def extract_rss(item: Item, xml_text: str) -> list[Extracted]:
    filtered: list[Extracted] = []
    for entry in parse_feed(xml_text):
        haystack = " ".join(
            part for part in (entry.title, entry.link, entry.guid, entry.matched, entry.description) if part
        )
        if item.include and not all(_pattern_matches(pat, haystack) for pat in item.include):
            continue
        if item.exclude and any(_pattern_matches(pat, haystack) for pat in item.exclude):
            continue
        filtered.append(entry)
        # Match legacy script/check: keep only the latest matching feed entry.
        break
    return filtered


def _soup(html: str) -> BeautifulSoup:
    try:
        return BeautifulSoup(html, "lxml")
    except Exception:
        return BeautifulSoup(html, "html.parser")


def extract_html(item: Item, html: str) -> list[Extracted]:
    values: list[str] = []
    if item.selector:
        soup = _soup(html)
        for node in soup.select(item.selector):
            if item.attr:
                raw = node.get(item.attr)
                if raw is None:
                    continue
                if isinstance(raw, list):
                    text = " ".join(str(v) for v in raw).strip()
                else:
                    text = str(raw).strip()
            else:
                text = node.get_text(" ", strip=True)
            if text:
                values.append(text)
    elif item.regex:
        try:
            for match in re.finditer(item.regex, html, flags=re.DOTALL):
                if match.lastindex:
                    text = (match.group(1) or "").strip()
                else:
                    text = (match.group(0) or "").strip()
                if text:
                    values.append(text)
        except re.error as exc:
            raise ValueError(f"invalid regex for {item.name}: {exc}") from exc
    else:
        raise ValueError(f"{item.name}: html items require selector or regex")

    filtered = apply_filters(values, item.include, item.exclude)
    if not filtered:
        return []
    return [Extracted(matched=filtered[0], title=item.name, link=item.url)]


def json_path(data: Any, query: str) -> Any:
    path = query.strip()
    if path.startswith("$"):
        path = path[1:]
    if path in {"", "."}:
        return data

    if not path.startswith(".") and not path.startswith("["):
        path = "." + path

    pos = 0
    current = data
    while pos < len(path):
        match = _JSON_TOKEN_RE.match(path, pos)
        if not match:
            raise ValueError(f"invalid JSON query: {query}")
        key, index = match.group(1), match.group(2)
        if key is not None:
            if not isinstance(current, dict) or key not in current:
                raise KeyError(f"JSON path {query} missing key {key}")
            current = current[key]
        else:
            idx = int(index)
            if not isinstance(current, list) or idx >= len(current):
                raise IndexError(f"JSON path {query} missing index {idx}")
            current = current[idx]
        pos = match.end()
    return current


def extract_json(item: Item, payload: str) -> list[Extracted]:
    try:
        data = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise ValueError(f"malformed JSON: {exc}") from exc

    value = json_path(data, item.query)
    if value is None:
        matched = ""
    elif isinstance(value, (dict, list)):
        matched = json.dumps(value, ensure_ascii=False)
    else:
        matched = str(value).strip()

    filtered = apply_filters([matched] if matched else [], item.include, item.exclude)
    if not filtered:
        return []
    return [Extracted(matched=filtered[0], title=item.name, link=item.url)]


def extract_item(item: Item, body: str) -> list[Extracted]:
    if item.type == "rss":
        return extract_rss(item, body)
    if item.type == "html":
        return extract_html(item, body)
    if item.type == "json":
        return extract_json(item, body)
    raise ValueError(f"unsupported item type: {item.type}")
