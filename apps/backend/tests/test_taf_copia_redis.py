"""La última copia buena del TAF se guarda en Redis: un reinicio o un rato sin pedidos no la pierde."""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from app.services.reportes_aeronauticos import awc, taf

_ENTRY = [{"icaoId": "SACO", "rawTAF": "TAF SACO 011100Z 0112/0212 36010KT CAVOK", "fcsts": [{"timeFrom": 1}]}]


class _MemoryRedis:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.ttls: dict[str, int | None] = {}

    async def read(self, key: str) -> str | None:
        return self.values.get(key)

    async def set(self, key: str, value: str, ex: int | None = None) -> None:
        self.values[key], self.ttls[key] = value, ex


@pytest.fixture
def redis(monkeypatch) -> _MemoryRedis:
    fake = _MemoryRedis()
    monkeypatch.setattr(taf._taf_store, "_redis_provider", lambda: fake)
    return fake


async def _fetch_and_restart(awc_fixtures) -> None:
    """Un pedido que sale bien y después un proceso nuevo: sin nada en memoria, con la copia en Redis."""
    awc_fixtures(taf={"SACO": _ENTRY})
    await taf.fetch_taf_entry("SACO")
    await asyncio.gather(*list(taf._taf_cache._background_saves))
    taf.clear_taf_cache()


async def test_a_fetched_taf_is_saved_for_three_hours(redis, awc_fixtures) -> None:
    await _fetch_and_restart(awc_fixtures)

    assert list(redis.ttls.values()) == [3 * 3600]


@pytest.mark.swr
async def test_after_a_restart_the_copy_answers_without_waiting_for_awc(redis, awc_fixtures) -> None:
    await _fetch_and_restart(awc_fixtures)
    release = asyncio.Event()

    class _HangingSource:
        async def taf(self, icao: str, *, timeout: float):
            await release.wait()
            return _ENTRY

    awc.set_source(_HangingSource())

    entry = await asyncio.wait_for(taf.fetch_taf_entry("SACO"), timeout=1.0)

    assert entry == _ENTRY[0]
    release.set()
    await taf._taf_cache.flush_refreshes()


async def test_when_awc_fails_after_a_restart_the_copy_is_served(redis, awc_fixtures) -> None:
    await _fetch_and_restart(awc_fixtures)
    awc_fixtures(fail=True)

    assert await taf.fetch_taf_entry("SACO") == _ENTRY[0]


async def test_a_copy_older_than_three_hours_is_not_served(redis, awc_fixtures, monkeypatch) -> None:
    await _fetch_and_restart(awc_fixtures)
    later = datetime.now(timezone.utc) + timedelta(hours=3, minutes=1)
    monkeypatch.setattr(taf._taf_store, "_wall_clock", lambda: later)
    awc_fixtures(fail=True)

    with pytest.raises(taf.TafFetchError):
        await taf.fetch_taf_entry("SACO")
