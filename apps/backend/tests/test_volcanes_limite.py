"""GET /api/volcanes is called by the header of every page load (nav badge), so it must not be the odd one out.

E2E audit H5: it allowed 10/minute per client while every sibling data endpoint allows 30. A crawl of ~50 page loads
got 16 HTTP 429, and people behind a shared address (mobile carriers, offices) would lose the volcano badge the same way.
The answer is cached for 2 hours (60 s while a volcano has no data), so the limit does not protect the upstream.
"""
from __future__ import annotations

from app.core.rate_limit import limiter

ENDPOINT = "app.routers.volcanes.get_volcanes_status"


def test_volcanes_allows_30_requests_per_minute():
    limites = limiter._route_limits[ENDPOINT]
    assert [str(l.limit) for l in limites] == ["30 per 1 minute"]
