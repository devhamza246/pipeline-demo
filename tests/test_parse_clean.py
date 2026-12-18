from pipeline_demo.clean import clean_document, content_hash
from pipeline_demo.parsers import discover_urls, parse_document
from tests.conftest import page


def test_discover_urls_absolute_same_host_deduped(source):
    urls = discover_urls(page("listing.html"), source)
    assert urls == ["https://example.test/doc/1", "https://example.test/doc/2"]


def test_parse_document_extracts_fields(source):
    d = parse_document(page("doc1.html"), "https://example.test/doc/1", source)
    assert d.title == " Rule on   widget safety "
    assert d.published == "2026-12-01"
    assert "final rule" in d.body


def test_parse_missing_title_returns_none(source):
    assert parse_document("<html><body>nothing</body></html>", "https://example.test/x", source) is None


def test_clean_normalises_whitespace_and_parses_date(source):
    d = clean_document(parse_document(page("doc1.html"), "https://example.test/doc/1", source))
    assert d.title == "Rule on widget safety"
    assert "  " not in d.body
    assert str(d.published) == "2026-12-01"
    assert len(d.content_hash) == 64


def test_hash_ignores_whitespace_differences():
    assert content_hash("A  b", "c\n d") == content_hash("A b", "c d")


def test_bad_date_becomes_none(source):
    html = page("doc1.html").replace("2026-12-01", "not-a-date")
    d = clean_document(parse_document(html, "https://example.test/doc/1", source))
    assert d.published is None
