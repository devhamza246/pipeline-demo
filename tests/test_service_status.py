"""The one line homelab reads to warn in Slack. Real Anthropic client and errors, fake HTTP: no network, no cost."""
import json

import anthropic
import httpx2
import pytest

from pipeline_demo.enrich import ClaudeEnricher

ANSWER = {"category": "notice", "summary": "S.", "entities": []}
KEY = "sk-ant-made-up"


def enrich_with(status: int, body: dict):
    transport = httpx2.MockTransport(lambda request: httpx2.Response(status, json=body))
    client = anthropic.Anthropic(api_key=KEY, max_retries=0, http_client=httpx2.Client(transport=transport))
    return ClaudeEnricher(client).enrich("Private title", "Notice text.")


def error(kind: str, message: str) -> dict:
    return {"type": "error", "error": {"type": kind, "message": message}}


def reply(text: str) -> dict:
    return {"id": "m", "type": "message", "role": "assistant", "model": "claude-haiku-5-5", "stop_reason": "end_turn",
            "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1},
            "content": [{"type": "text", "text": text}]}


def alert_lines(capfd) -> list[str]:
    return [line for line in capfd.readouterr().err.splitlines() if "HOMELAB_ALERT" in line]


@pytest.mark.parametrize("status, body, state", [
    (401, error("authentication_error", "invalid x-api-key"), "key"),
    (400, error("invalid_request_error", "Your credit balance is too low to access the Anthropic API."), "credit"),
    (400, error("invalid_request_error", "You have reached your specified API usage limits."), "credit"),
    (402, error("billing_error", "Payment required"), "credit"),
    (404, error("not_found_error", "model: claude-haiku-5-5"), "model"),
])
def test_a_problem_hamza_must_fix_is_reported_and_the_keyword_label_still_used(capfd, status, body, state):
    assert enrich_with(status, body).labelled_by == "stub"
    assert alert_lines(capfd) == ['HOMELAB_ALERT {"service": "claude", "state": "%s"}' % state]


@pytest.mark.parametrize("status, body", [
    (429, error("rate_limit_error", "This request would exceed your rate limit.")),
    (529, error("overloaded_error", "Overloaded")),
    (500, error("api_error", "Internal server error")),
    (400, error("invalid_request_error", "max_tokens: must be positive")),
])
def test_problems_that_pass_or_are_ours_are_not_reported(capfd, status, body):
    assert enrich_with(status, body).labelled_by == "stub"
    assert alert_lines(capfd) == []


def test_an_answer_is_reported_as_ok(capfd):
    assert enrich_with(200, reply(json.dumps(ANSWER))).labelled_by == "claude"
    assert alert_lines(capfd) == ['HOMELAB_ALERT {"service": "claude", "state": "ok"}']


def test_an_unusable_answer_still_means_the_service_works(capfd):
    assert enrich_with(200, reply("not json")).labelled_by == "stub"
    assert alert_lines(capfd) == ['HOMELAB_ALERT {"service": "claude", "state": "ok"}']


def test_the_daily_limit_of_this_app_is_not_reported(capfd):
    enricher = ClaudeEnricher(client=None, max_calls=0)
    assert enricher.enrich("t", "b").labelled_by == "stub"
    assert alert_lines(capfd) == []
