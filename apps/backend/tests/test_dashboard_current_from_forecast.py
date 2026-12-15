"""El "ahora" del dashboard cuando Open-Meteo `current` no responde (FRA-468, fase 2).

Tras un arranque en frío del plan gratis de Render no queda copia en memoria; si Open-Meteo contesta
429 y la copia del "ahora" en Redis ya venció, `aggregate_current` falla. Antes eso era un 503 aunque el
pronóstico guardado siguiera ahí. Ahora el "ahora" sale de la hora más cercana del pronóstico horario,
marcado como viejo (`stale`, `from_forecast`) y con `observed_at` = cuándo se trajo ese pronóstico, así
la web muestra su antigüedad real. Nada toca la red: Open-Meteo responde 429 vía respx.
"""
from __future__ import annotations

import dataclasses
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import httpx
import pytest
import respx
from fastapi import HTTPException
from httpx import AsyncClient

from app.core.config import Settings
from app.routers.weather import _today_index
from app.services.dashboard_builder import AR_TZ, current_from_forecast
from app.services.hourly_slots import nearest_hour_index
from tests.test_dashboard import _make_current_response, _make_hourly, _make_multi_model

pytestmark = pytest.mark.usefixtures("frozen_ar_today", "fresh_rate_limit")

DASHBOARD_URL = "/api/weather/dashboard?lat=-31.4&lon=-64.2"
OM_URL = "https://api.open-meteo.com/v1/forecast"
AGGREGATE_FN = "app.routers.weather.aggregate_current"
DAILY_FN = "app.routers.weather.get_multi_model_daily"
HOURLY_FN = "app.routers.weather.get_hourly_forecast_ext"


def _stored_hourly(age: timedelta = timedelta(hours=5), **overrides):
    """Serie horaria como la que vuelve de Redis: armada hace `age`."""
    hourly = _make_hourly(**overrides)
    return dataclasses.replace(hourly, fetched_at=datetime.now(timezone.utc) - age)


def _now_index() -> int:
    index = nearest_hour_index(_make_hourly(), datetime.now(timezone.utc))
    assert index is not None
    return index


# ---------------------------------------------------------------------------
# El camino real: Open-Meteo responde 429 y no hay copia del "ahora"
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
@pytest.mark.integration
async def test_a_429_without_a_stored_now_serves_the_stored_forecast_instead_of_a_503(
    async_client: AsyncClient,
):
    idx = _now_index()
    hourly = _stored_hourly(temps_c={idx: 14.0}, wind_dirs_deg={idx: 0.0}, humidities={idx: 80.0})
    with (
        respx.mock(assert_all_called=False) as router,
        patch(DAILY_FN, new_callable=AsyncMock, return_value=_make_multi_model()),
        patch(HOURLY_FN, new_callable=AsyncMock, return_value=hourly),
    ):
        om = router.get(OM_URL).mock(return_value=httpx.Response(429, json={"error": True}))
        response = await async_client.get(DASHBOARD_URL)

    assert om.called  # el "ahora" de verdad fue a Open-Meteo y recibió el 429
    assert response.status_code == 200
    data = response.json()
    current = data["current"]
    assert current["from_forecast"] is True
    assert current["stale"] is True
    assert current["source"] == "openmeteo"
    assert current["temp_c"] == 14.0
    assert current["humidity"] == 80.0
    assert current["wind_dir_cardinal"] == "N"  # viento que viene del norte
    assert data["degraded"] is True
    # La antigüedad que ve la web es la del pronóstico guardado, no la hora en punto.
    observed_at = datetime.fromisoformat(current["observed_at"].replace("Z", "+00:00"))
    assert observed_at == hourly.fetched_at


@pytest.mark.asyncio
@pytest.mark.integration
async def test_without_current_nor_hourly_the_dashboard_is_still_a_503(async_client: AsyncClient):
    """Sin ninguna de las dos series no se inventa un "ahora"."""
    with (
        patch(AGGREGATE_FN, new_callable=AsyncMock,
              side_effect=HTTPException(status_code=503, detail="all_sources_unavailable")),
        patch(DAILY_FN, new_callable=AsyncMock, return_value=_make_multi_model()),
        patch(HOURLY_FN, new_callable=AsyncMock, return_value=None),
    ):
        response = await async_client.get(DASHBOARD_URL)

    assert response.status_code == 503
    assert response.json()["detail"] == "current_unavailable"


@pytest.mark.asyncio
@pytest.mark.integration
async def test_a_fresh_now_is_not_marked_as_coming_from_the_forecast(async_client: AsyncClient):
    with (
        patch(AGGREGATE_FN, new_callable=AsyncMock, return_value=_make_current_response()),
        patch(DAILY_FN, new_callable=AsyncMock, return_value=_make_multi_model()),
        patch(HOURLY_FN, new_callable=AsyncMock, return_value=_make_hourly()),
    ):
        response = await async_client.get(DASHBOARD_URL)

    assert response.status_code == 200
    assert response.json()["current"]["from_forecast"] is False


# ---------------------------------------------------------------------------
# current_from_forecast (función pura)
# ---------------------------------------------------------------------------

def test_the_forecast_now_takes_the_nearest_hour_and_is_marked_stale():
    now = datetime.now(timezone.utc)
    idx = _now_index()
    hourly = _stored_hourly(temps_c={idx: 3.0}, wind_speeds={idx: 30.0}, weather_codes={idx: 61})

    result = current_from_forecast(-31.4, -64.2, hourly, now)

    assert result is not None
    assert result.temp_c == 3.0
    assert result.wind_speed_kmh == 30.0
    assert result.weather_code == 61
    assert result.feels_like_c is not None and result.feels_like_c < 3.0  # wind chill
    assert result.meta.stale is True
    assert result.meta.reason == "forecast_fallback"
    assert result.meta.observed_at == hourly.fetched_at


def test_a_series_that_no_longer_covers_now_gives_no_forecast_now():
    later = datetime.now(timezone.utc) + timedelta(days=3)  # la serie de 48 h ya terminó
    assert current_from_forecast(-31.4, -64.2, _stored_hourly(), later) is None


def test_no_temperature_at_the_hour_gives_no_forecast_now():
    idx = _now_index()
    hourly = _stored_hourly(temps_c={idx: None})
    assert current_from_forecast(-31.4, -64.2, hourly, datetime.now(timezone.utc)) is None


def test_no_series_gives_no_forecast_now():
    assert current_from_forecast(-31.4, -64.2, None, datetime.now(timezone.utc)) is None


def test_a_copy_without_fetched_at_keeps_its_age_unknown():
    hourly = dataclasses.replace(_make_hourly(), fetched_at=None)
    result = current_from_forecast(-31.4, -64.2, hourly, datetime.now(timezone.utc))
    assert result is not None
    assert result.meta.observed_at is None
    assert result.meta.stale is True


# ---------------------------------------------------------------------------
# Índice de hoy en el pronóstico diario (una copia guardada puede haber cruzado la medianoche)
# ---------------------------------------------------------------------------

def test_today_index_skips_a_day_that_already_passed():
    now = datetime(2026, 12, 15, 4, 0, tzinfo=timezone.utc)  # 01:00 del 15 en Argentina
    assert now.astimezone(AR_TZ).date().isoformat() == "2026-12-15"
    assert _today_index(["2026-12-14", "2026-12-15", "2026-12-16"], now) == 1


def test_today_index_is_zero_when_today_is_not_in_the_series():
    now = datetime(2026, 12, 15, 15, 0, tzinfo=timezone.utc)
    assert _today_index(["2026-05-20", "2026-05-21"], now) == 0
    assert _today_index([], now) == 0


# ---------------------------------------------------------------------------
# La copia del pronóstico dura 24 h; la del "ahora" sigue en 3 h
# ---------------------------------------------------------------------------

def test_the_stored_forecast_lives_a_day_and_the_stored_now_three_hours():
    fields = Settings.model_fields
    assert fields["openmeteo_last_good_ttl_forecast_seconds"].default == 86400
    assert fields["openmeteo_last_good_ttl_current_seconds"].default == 10800
