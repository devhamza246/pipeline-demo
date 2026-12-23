from __future__ import annotations

import time
from typing import Callable
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx


MAX_REDIRECTS = 5


class RobotsDenied(Exception):
    pass


class Fetcher:
    """Polite HTTP GET: robots.txt first (for every redirect hop too), honest User-Agent, rate limit
    (or the site's Crawl-delay if longer), in-memory cache."""

    def __init__(self, client: httpx.Client, user_agent: str, min_interval: float = 1.0,
                 sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic):
        self.client, self.user_agent, self.min_interval = client, user_agent, min_interval
        self._sleep, self._clock = sleep, clock
        self._last: float | None = None
        self._robots: dict[str, RobotFileParser | None] = {}
        self._cache: dict[str, str] = {}

    def _request(self, url: str) -> httpx.Response:
        if self._last is not None:
            wait = self.min_interval - (self._clock() - self._last)
            if wait > 0:
                self._sleep(wait)
        try:
            return self.client.get(url, headers={"User-Agent": self.user_agent}, timeout=20, follow_redirects=False)
        finally:
            self._last = self._clock()

    def _follow(self, url: str, check: Callable[[str], None] = lambda url: None) -> httpx.Response:
        """GET `url`, following redirects by hand so `check` sees every address before it is requested."""
        for _ in range(MAX_REDIRECTS + 1):
            check(url)
            resp = self._request(url)
            if not resp.has_redirect_location:
                return resp
            url = urljoin(url, resp.headers["location"])
        raise httpx.TooManyRedirects(f"more than {MAX_REDIRECTS} redirects")

    def _require_allowed(self, url: str) -> None:
        if not self._allowed(url):
            raise RobotsDenied(f"robots.txt does not allow {url}")

    def _allowed(self, url: str) -> bool:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self._robots:
            resp = self._follow(f"{origin}/robots.txt")
            if resp.status_code in (401, 403, 429) or resp.status_code >= 500:
                self._robots[origin] = None            # unreadable: fail closed
            elif resp.status_code >= 400:
                self._robots[origin] = RobotFileParser()  # no robots.txt: allow all
                self._robots[origin].parse([])
            else:
                rp = RobotFileParser()
                rp.parse(resp.text.splitlines())
                self._robots[origin] = rp
                self.min_interval = max(self.min_interval, float(rp.crawl_delay(self.user_agent) or 0))
        rp = self._robots[origin]
        return rp is not None and rp.can_fetch(self.user_agent, url)

    def get(self, url: str) -> str:
        if url in self._cache:
            return self._cache[url]
        resp = self._follow(url, self._require_allowed)
        resp.raise_for_status()
        self._cache[url] = resp.text
        return resp.text
