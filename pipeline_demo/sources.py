"""Source definitions. Each source is data: URLs plus CSS selectors."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, eq=False)
class Source:
    name: str
    base_url: str
    listing_url: str
    item_selector: str    # <a> elements on the listing page
    title_selector: str
    date_selector: str
    body_selector: str
    max_items: int = 20
    categories: tuple = ("rule", "notice", "report", "other")
    category_rules: dict | None = None  # keyword rules for the offline stub enricher


# Shipped sources. Both are intended for automated reading, but robots.txt is
# re-checked at every run and the README records when it was last verified.
SOURCES: dict[str, Source] = {
    "books": Source(
        name="books",
        base_url="https://books.toscrape.com",
        listing_url="https://books.toscrape.com/catalogue/category/books_1/index.html",
        item_selector="article.product_pod h3 a",
        title_selector="div.product_main h1",
        date_selector="div.product_main p.instock",  # no date on this site; stays None
        body_selector="#product_description + p",
        categories=("crime", "romance", "history", "science", "other"),
        category_rules={
            "crime": ["murder", "detective", "killer", "crime", "police", "thriller"],
            "romance": ["love", "romance", "wedding", "heart"],
            "history": ["history", "war", "century", "empire", "historical"],
            "science": ["science", "universe", "physics", "evolution", "brain"],
        },
    ),
}
