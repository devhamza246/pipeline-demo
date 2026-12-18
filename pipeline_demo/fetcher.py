from __future__ import annotations

import time
from typing import Callable
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx


class RobotsDenied(Exception):
    pass


class Fetcher:
    """Polite HTTP GET: robots.txt first, honest User-Agent, rate limit, in-memory cache."""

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
            return self.client.get(url, headers={"User-Agent": self.user_agent}, timeout=20)
        finally:
            self._last = self._clock()

    def _allowed(self, url: str) -> bool:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        if origin not in self._robots:
            resp = self._request(f"{origin}/robots.txt")
            if resp.status_code in (401, 403) or resp.status_code >= 500:
                self._robots[origin] = None            # unreadable: fail closed
            elif resp.status_code >= 400:
                self._robots[origin] = RobotFileParser()  # no robots.txt: allow all
                self._robots[origin].parse([])
            else:
                rp = RobotFileParser()
                rp.parse(resp.text.splitlines())
                self._robots[origin] = rp
        rp = self._robots[origin]
        return rp is not None and rp.can_fetch(self.user_agent, url)

    def get(self, url: str) -> str:
        if url in self._cache:
            return self._cache[url]
        if not self._allowed(url):
            raise RobotsDenied(f"robots.txt does not allow {url}")
        resp = self._request(url)
        resp.raise_for_status()
        self._cache[url] = resp.text
        return resp.text
