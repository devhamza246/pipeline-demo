from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urldefrag, urljoin, urlsplit

from bs4 import BeautifulSoup

from .sources import Source


@dataclass
class RawDocument:
    url: str
    title: str
    published: str | None
    body: str


def discover_urls(html: str, source: Source) -> list[str]:
    host = urlsplit(source.base_url).netloc
    seen: dict[str, None] = {}
    for a in BeautifulSoup(html, "html.parser").select(source.item_selector):
        href = a.get("href")
        if not href:
            continue
        url = urldefrag(urljoin(source.listing_url, href))[0]
        if urlsplit(url).netloc == host:
            seen.setdefault(url)
    return list(seen)[: source.max_items]


def parse_document(html: str, url: str, source: Source) -> RawDocument | None:
    soup = BeautifulSoup(html, "html.parser")
    title = soup.select_one(source.title_selector)
    body = soup.select_one(source.body_selector)
    if title is None or body is None:
        return None
    date_el = soup.select_one(source.date_selector)
    published = None
    if date_el is not None:
        published = date_el.get("datetime") or None
    return RawDocument(url, title.get_text(), published, body.get_text(" "))
