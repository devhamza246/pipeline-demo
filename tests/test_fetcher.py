import httpx
import pytest

from pipeline_demo.fetcher import Fetcher, RobotsDenied

ROBOTS_DENY = "User-agent: *\nDisallow: /private\n"


def make(handler, sleeps=None):
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return Fetcher(client, user_agent="pipeline-demo-test", min_interval=2.0,
                   sleep=(sleeps.append if sleeps is not None else (lambda s: None)),
                   clock=lambda: 0.0)


def handler(request):
    if request.url.path == "/robots.txt":
        return httpx.Response(200, text=ROBOTS_DENY)
    return httpx.Response(200, text=f"ok {request.url.path}")


def test_denied_path_is_refused_and_not_requested():
    seen = []
    def h(req):
        seen.append(req.url.path)
        return handler(req)
    f = make(h)
    with pytest.raises(RobotsDenied):
        f.get("https://example.test/private/x")
    assert "/private/x" not in seen


def test_allowed_path_fetched_and_cached():
    seen = []
    def h(req):
        seen.append(req.url.path)
        return handler(req)
    f = make(h)
    assert f.get("https://example.test/a") == "ok /a"
    assert f.get("https://example.test/a") == "ok /a"
    assert seen.count("/a") == 1
    assert seen.count("/robots.txt") == 1


def test_rate_limit_sleeps_between_requests():
    sleeps = []
    f = make(handler, sleeps)
    f.get("https://example.test/a")
    f.get("https://example.test/b")
    assert sleeps and sleeps[0] == 2.0


def test_sends_honest_user_agent():
    agents = []
    def h(req):
        agents.append(req.headers["user-agent"])
        return handler(req)
    make(h).get("https://example.test/a")
    assert all("pipeline-demo-test" in a for a in agents)


def test_missing_robots_means_allowed():
    def h(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, text="fine")
    assert make(h).get("https://example.test/x") == "fine"


def test_robots_server_error_is_fail_closed():
    def h(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(503)
        return httpx.Response(200, text="fine")
    with pytest.raises(RobotsDenied):
        make(h).get("https://example.test/x")
