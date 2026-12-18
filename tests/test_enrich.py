import json

import pytest

from pipeline_demo.enrich import ClaudeEnricher, Enrichment, StubEnricher, parse_enrichment


def test_stub_is_deterministic_and_categorises():
    e = StubEnricher()
    a = e.enrich("Rule on widget safety", "The agency adopts a final rule.")
    assert a == e.enrich("Rule on widget safety", "The agency adopts a final rule.")
    assert a.category == "rule"
    assert a.summary


def test_stub_notice_and_other():
    e = StubEnricher()
    assert e.enrich("Notice of public meeting", "meeting").category == "notice"
    assert e.enrich("Something", "else entirely").category == "other"


def test_parse_enrichment_valid_and_fenced():
    raw = '```json\n{"category":"rule","summary":"s","entities":["ACME"]}\n```'
    assert parse_enrichment(raw) == Enrichment("rule", "s", ["ACME"])


def test_parse_enrichment_rejects_unknown_category():
    with pytest.raises(ValueError):
        parse_enrichment('{"category":"banana","summary":"s","entities":[]}')


class FakeClient:
    def __init__(self, reply):
        self.reply, self.calls = reply, 0
        self.messages = self
    def create(self, **kw):
        self.calls += 1
        class R: pass
        r = R(); c = R(); c.text = self.reply; r.content = [c]
        return r


def test_claude_enricher_uses_client_and_cap_falls_back_to_stub():
    reply = json.dumps({"category": "rule", "summary": "x", "entities": []})
    client = FakeClient(reply)
    e = ClaudeEnricher(client, max_calls=1)
    assert e.enrich("t", "b").summary == "x"
    second = e.enrich("Notice of meeting", "b")
    assert client.calls == 1 and second.category == "notice"
    assert e.capped is True


def test_claude_enricher_bad_reply_falls_back():
    e = ClaudeEnricher(FakeClient("not json"), max_calls=5)
    assert e.enrich("Notice of x", "b").category == "notice"
    assert e.fallbacks == 1


def test_stub_entities_skip_sentence_starters():
    e = StubEnricher().enrich("t", "The Agency met ACME Corp. Effective January.")
    assert "The" not in e.entities and "Effective" not in e.entities and "ACME Corp" in e.entities


def test_stub_uses_source_rules_and_claude_validates_source_categories():
    rules = {"crime": ["murder"]}
    assert StubEnricher(rules).enrich("A Murder", "x").category == "crime"
    with pytest.raises(ValueError):
        parse_enrichment('{"category":"rule","summary":"s","entities":[]}', ("crime", "other"))
