"""Latency measurement: what Sentry samples, how the alert job is told apart and whether a response came from cache."""
from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from app import main
from app.core import cache_status, sampling
from app.core.cache import FetchRefused, SingleFlightCache


def _ctx(path: str, **extra) -> dict:
    return {"asgi_scope": {"path": path}, "parent_sampled": None, **extra}


@pytest.mark.parametrize(
    ("path", "rate"),
    [("/api/weather/dashboard", 1.0), ("/api/alertas-smn", 1.0), ("/api/alertas/evaluar", 0.1), ("/health", 0.0), ("/healthz", 0.0)],
)
def test_sample_rate_by_path(path, rate) -> None:
    assert sampling.traces_sampler(_ctx(path)) == rate


def test_a_context_without_a_request_is_sampled_at_the_default_rate() -> None:
    assert sampling.traces_sampler({}) == 1.0


def test_the_caller_cannot_decide_the_sampling() -> None:
    assert sampling.traces_sampler(_ctx("/api/volcanes", parent_sampled=False)) == 1.0


@pytest.mark.parametrize(("value", "rate"), [("0.25", 0.25), ("0", 0.0), ("", 1.0), ("nan", 1.0), ("2", 1.0), ("all", 1.0)])
def test_the_rate_of_user_reads_can_be_lowered_by_environment(monkeypatch, value, rate) -> None:
    monkeypatch.setenv("SENTRY_TRACES_SAMPLE_RATE", value)
    assert sampling.traces_sampler(_ctx("/api/volcanes")) == rate


@pytest.fixture
def tally():
    token = cache_status.start()
    yield
    cache_status.reset(token)


def _cache() -> SingleFlightCache:
    return SingleFlightCache(maxsize=4, ttl=60)


async def _value() -> int:
    return 1


async def _nothing() -> None:
    return None


async def test_first_lookup_is_a_miss_and_the_next_a_hit() -> None:
    cache = _cache()
    for expected in ("miss", "hit"):
        token = cache_status.start()
        await cache.get_or_fetch("k", _value)
        assert cache_status.status() == expected
        cache_status.reset(token)


async def test_a_response_with_both_is_partial(tally) -> None:
    cache = _cache()
    await cache.get_or_fetch("a", _value)
    await cache.get_or_fetch("a", _value)
    assert cache_status.status() == "partial"


async def test_a_request_that_waits_for_another_requests_fetch_is_a_miss() -> None:
    cache, release = _cache(), asyncio.Event()

    async def _slow() -> int:
        await release.wait()
        return 1

    async def _request() -> str:
        cache_status.start()  # each task has its own context, like each request
        await cache.get_or_fetch("k", _slow)
        return cache_status.status()

    tasks = [asyncio.create_task(_request()) for _ in range(2)]
    await asyncio.sleep(0)
    release.set()
    assert await asyncio.gather(*tasks) == ["miss", "miss"]


async def test_a_remembered_failure_does_not_wait() -> None:
    cache = _cache()
    await cache.get_or_fetch("k", _nothing)
    cache_status.start()
    await cache.get_or_fetch("k", _nothing)
    assert cache_status.status() == "hit"


async def test_a_value_derived_only_from_cached_series_is_a_hit() -> None:
    series, derived = _cache(), _cache()
    await series.get_or_fetch("s", _value)
    cache_status.start()
    await derived.get_or_fetch("d", lambda: series.get_or_fetch("s", _value))
    assert cache_status.status() == "hit"


async def test_a_refused_fetch_asked_nobody(tally) -> None:
    async def _refused() -> int:
        raise FetchRefused("budget")

    with pytest.raises(FetchRefused):
        await _cache().get_or_fetch("k", _refused)
    assert cache_status.status() == "none"


async def test_lookups_outside_a_request_are_ignored() -> None:
    await _cache().get_or_fetch("k", _value)
    assert cache_status.status() == "none"


def test_sentry_receives_the_cache_status_and_the_kind_of_traffic(monkeypatch) -> None:
    """End to end with the real SDK: both attributes reach the transaction of each request, and health checks are not sent."""
    import sentry_sdk
    from sentry_sdk.scope import Scope
    from sentry_sdk.transport import Transport

    from app.services import oavv

    sent: list[dict] = []

    class Capture(Transport):
        def capture_envelope(self, envelope):  # noqa: ANN001
            sent.extend(i.payload.json for i in envelope.items if i.headers.get("type") == "transaction")

    async def _no_volcanoes() -> list:
        return []

    monkeypatch.setattr(oavv, "_fetch_all_volcanes", _no_volcanoes)
    oavv._volcanes_cache.clear()
    sentry_sdk.init(dsn="https://k@o0.ingest.sentry.io/1", transport=Capture, traces_sampler=sampling.traces_sampler)
    try:
        client = TestClient(main.app)
        for path in ("/api/volcanes", "/api/volcanes", "/health"):
            client.get(path)
        sentry_sdk.flush()
    finally:
        oavv._volcanes_cache.clear()
        Scope.get_global_scope().set_client(None)
        Scope.get_isolation_scope().set_client(None)
        Scope.get_current_scope().set_client(None)

    assert [(t["transaction"], t["contexts"]["trace"]["data"]["cache.status"], t["contexts"]["trace"]["data"]["traffic"]) for t in sent] == [
        ("/api/volcanes", "miss", "user"),
        ("/api/volcanes", "hit", "user"),
    ]
