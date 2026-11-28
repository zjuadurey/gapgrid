"""Polite HTTP client with retry/backoff, shared by all collectors."""
from __future__ import annotations

import time

import requests

USER_AGENT = "gapgrid/0.1 (personal literature mapping tool)"


class Client:
    def __init__(self, min_interval: float = 1.0, max_retries: int = 5, session: requests.Session | None = None):
        self.s = session or requests.Session()
        self.s.headers["User-Agent"] = USER_AGENT
        self.min_interval = min_interval
        self.max_retries = max_retries
        self._last = 0.0

    def _wait(self) -> None:
        dt = time.monotonic() - self._last
        if dt < self.min_interval:
            time.sleep(self.min_interval - dt)
        self._last = time.monotonic()

    def request(self, method: str, url: str, **kw) -> requests.Response:
        kw.setdefault("timeout", 30)
        for attempt in range(self.max_retries):
            self._wait()
            try:
                r = self.s.request(method, url, **kw)
            except requests.RequestException:
                if attempt == self.max_retries - 1:
                    raise
                time.sleep(2 ** attempt)
                continue
            if r.status_code in (429, 500, 502, 503, 504):
                retry_after = r.headers.get("Retry-After")
                delay = float(retry_after) if retry_after and retry_after.isdigit() else 2 ** (attempt + 1)
                time.sleep(min(delay, 120))
                continue
            r.raise_for_status()
            return r
        r.raise_for_status()
        return r

    def get_json(self, url: str, **kw):
        return self.request("GET", url, **kw).json()

    def post_json(self, url: str, **kw):
        return self.request("POST", url, **kw).json()
