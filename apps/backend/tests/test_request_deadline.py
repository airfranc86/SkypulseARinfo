"""Total deadline of the read routes: a slow external source never holds the answer past `request_deadline_seconds`.

Every test makes a source hang until the test releases it, so "the answer arrived" cannot depend on the source.
`wait_for(..., 2)` is the safety net: without the deadline the request would hang and the test fails there.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest

from app.core import deadline
from app.core.config import settings
from tests.test_dashboard import _make_current_response, _make_daily_ext
from app.services.openmeteo import MultiModelDailyData

URL = "lat=-31.4&lon=-64.2"


@pytest.fixture(autouse=True)
def short_deadline(monkeypatch):
    monkeypatch.setattr(settings, "request_deadline_seconds", 0.2)


@pytest.fixture(autouse=True)
def no_rate_limit():
    from app.core.rate_limit import limiter
    limiter.reset()
    yield
    limiter.reset()


class Hang:
    """A source that does not answer until `release()`; remembers whether it was cancelled or finished."""

    def __init__(self, result=None) -> None:
        self.result = result
        self.event = asyncio.Event()
        self.cancelled = False
        self.finished = False

    async def __call__(self, *args, **kwargs):
        try:
            await self.event.wait()
        except asyncio.CancelledError:
            self.cancelled = True
            raise
        self.finished = True
        return self.result


@pytest.fixture
async def hang():
    made: list[Hang] = []

    def make(result=None) -> Hang:
        made.append(Hang(result))
        return made[-1]

    yield make
    for source in made:
        source.event.set()
    await deadline.drain()


async def _get(client, path: str):
    return await asyncio.wait_for(client.get(path), timeout=2)


def _daily() -> MultiModelDailyData:
    return MultiModelDailyData(
        models={"ecmwf_ifs025": _make_daily_ext()},
        consensus_pct_per_day=[100.0] * 7,
        rain_consensus_per_day=["all_agree_dry"] * 7,
    )


# -- the helper -----------------------------------------------------------------------------------

async def test_late_source_is_reported_and_left_running(hang):
    slow = hang("late value")

    async def fast():
        return 1

    got = await asyncio.wait_for(deadline.gather_within(0.05, {"a": fast(), "b": slow()}), 2)

    assert got.values["a"] == 1
    assert isinstance(got.values["b"], deadline.SourceTimeout)
    assert got.missing == ["b"]
    assert not slow.cancelled          # cancelling a download can wedge the shared httpx pool
    slow.event.set()
    await deadline.drain()
    assert slow.finished               # so it still fills the cache for the next request


async def test_late_source_uses_its_cached_copy(hang):
    got = await deadline.gather_within(0.05, {"a": hang()()}, fallbacks={"a": lambda: "copy"})

    assert got.values["a"] == "copy"
    assert got.missing == []


async def test_failed_source_is_missing_and_keeps_its_error():
    async def boom():
        raise ValueError("x")

    got = await deadline.gather_within(1, {"a": boom()})

    assert isinstance(got.values["a"], ValueError)
    assert got.missing == ["a"]


# -- the routes -----------------------------------------------------------------------------------

async def test_dashboard_answers_without_the_slow_sources(async_client, monkeypatch, hang):
    slow_metar, slow_hourly = hang(), hang()
    monkeypatch.setattr("app.routers.weather.aggregate_current", AsyncMock(return_value=_make_current_response()))
    monkeypatch.setattr("app.routers.weather.get_multi_model_daily", AsyncMock(return_value=_daily()))
    monkeypatch.setattr("app.routers.weather.get_nearest_metar_observation", slow_metar)
    monkeypatch.setattr("app.routers.weather.get_hourly_forecast_ext", slow_hourly)

    response = await _get(async_client, f"/api/weather/dashboard?{URL}")

    assert response.status_code == 200
    missing = response.json()["missing_sources"]
    assert {"metar", "hourly_forecast"} <= set(missing)
    assert "daily_forecast" not in missing
    assert "metar" in response.headers["X-Missing-Sources"]


async def test_dashboard_without_daily_forecast_is_503_on_time(async_client, monkeypatch, hang):
    monkeypatch.setattr("app.routers.weather.aggregate_current", AsyncMock(return_value=_make_current_response()))
    monkeypatch.setattr("app.routers.weather.get_multi_model_daily", hang())
    monkeypatch.setattr("app.routers.weather.get_hourly_forecast_ext", AsyncMock(return_value=None))

    response = await _get(async_client, f"/api/weather/dashboard?{URL}")

    assert response.status_code == 503
    assert response.json()["detail"] == "forecast_unavailable"
    assert "daily_forecast" in response.headers["X-Missing-Sources"]
    assert response.headers["Retry-After"]


class SlowOpenMeteo:
    """The real request module and caches with a network that hangs."""

    def __init__(self, hang_factory) -> None:
        self.gate = hang_factory(None)

    async def get_json(self, params, failure_message, *log_args):
        return await self.gate()


@pytest.fixture
def slow_openmeteo(hang):
    from app.services.openmeteo_source import set_source

    source = SlowOpenMeteo(hang)
    previous = set_source(source)
    yield source
    set_source(previous)


@pytest.mark.parametrize(
    ("path", "source_name"),
    [
        ("/api/weather/current", "current"),
        ("/api/tools/tender-ropa", "hourly_forecast"),
        ("/api/tools/tender-ropa/forecast", "hourly_forecast"),
        ("/api/tools/hacer-deporte", "hourly_forecast"),
        ("/api/tools/lavar-coche", "hourly_forecast"),
        ("/api/tools/sensacion-termica", "current"),
        ("/api/tools/cota-de-nieve", "current"),
        ("/api/incendios", "hourly_forecast"),
    ],
)
async def test_openmeteo_routes_answer_503_on_time(async_client, slow_openmeteo, path, source_name):
    response = await _get(async_client, f"{path}?{URL}")

    assert response.status_code == 503
    assert source_name in response.headers["X-Missing-Sources"]


async def test_niebla_answers_503_on_time(async_client, slow_openmeteo, monkeypatch, hang):
    monkeypatch.setattr("app.routers.niebla.get_nearest_metar_visibility", hang())
    monkeypatch.setattr("app.routers.niebla.get_nearest_taf_hourly", hang())

    response = await _get(async_client, f"/api/niebla?{URL}")

    assert response.status_code == 503
    assert "visibility_forecast" in response.headers["X-Missing-Sources"]


async def test_current_serves_the_cached_copy_when_open_meteo_is_slow(async_client, monkeypatch, hang):
    from app.services.openmeteo import OpenMeteoCurrent

    copy = OpenMeteoCurrent(
        temp_c=20.0, feels_like_c=19.0, humidity=50.0, wind_speed_kmh=10.0, wind_dir_deg=90.0,
        pressure_hpa=1012.0, precip_1h_mm=0.0, cloud_cover=0.0, weather_code=0, description=None,
        fetched_at=datetime.now(timezone.utc),
    )
    monkeypatch.setattr("app.routers.weather.aggregate_current", hang())
    monkeypatch.setattr("app.services.openmeteo.peek_current", lambda lat, lon: copy)

    response = await _get(async_client, f"/api/weather/current?{URL}")

    assert response.status_code == 200
    assert response.json()["temp_c"] == 20.0
    assert response.json()["meta"]["cache_hit"] is True


async def test_metar_answers_503_on_time(async_client, checkwx_counter, monkeypatch, hang):
    slow = hang({})
    monkeypatch.setattr("app.services.checkwx.fetch_metar", slow)

    response = await _get(async_client, "/api/metar?icao=SAEZ")

    assert response.status_code == 503
    assert response.json()["detail"] == "metar_unavailable"
    assert response.headers["X-Missing-Sources"] == "checkwx"
    assert not slow.cancelled


async def test_taf_answers_503_on_time(async_client, monkeypatch, hang):
    monkeypatch.setattr("app.routers.taf.fetch_taf_entry", hang())

    response = await _get(async_client, "/api/taf?icao=SACO")

    assert response.status_code == 503
    assert response.headers["X-Missing-Sources"] == "taf"


async def test_smn_alerts_answer_unverified_on_time(async_client, monkeypatch, hang):
    from app.schemas.smn_alertas import SmnAlertasResponse

    unverified = SmnAlertasResponse(alertas=[], available=False, fetched_at=datetime.now(timezone.utc))
    monkeypatch.setattr("app.routers.smn_alertas.get_smn_alertas", hang())
    monkeypatch.setattr("app.routers.smn_alertas.peek_smn_alertas", lambda lat=None, lon=None: unverified)

    response = await _get(async_client, "/api/alertas-smn")

    assert response.status_code == 200
    assert response.json()["available"] is False
    assert response.headers["X-Missing-Sources"] == "smn_alerts"


async def test_volcanoes_answer_no_data_on_time(async_client, monkeypatch, hang):
    from app.services import oavv

    oavv._volcanes_cache.clear()
    monkeypatch.setattr(oavv, "_last_response", None)
    monkeypatch.setattr(oavv, "_fetch_all_volcanes", hang([]))

    response = await _get(async_client, "/api/volcanes")

    body = response.json()
    assert response.status_code == 200
    assert body["available"] is False
    assert body["total"] == 0
    assert {v["alert_level"] for v in body["volcanes"]} == {"sin_datos"}
    assert response.headers["X-Missing-Sources"] == "oavv"


async def test_earthquakes_answer_503_on_time(async_client, monkeypatch, hang):
    monkeypatch.setattr("app.routers.earthquakes.get_recent_earthquakes", hang())

    response = await _get(async_client, f"/api/earthquakes/recent?{URL}")

    assert response.status_code == 503
    assert response.headers["X-Missing-Sources"] == "earthquakes"
