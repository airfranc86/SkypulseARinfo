"""Dashboard 7-day card with the ECMWF anchor (FRA-322, PR 1): builder and HTTP contract.

The pure rules live in test_daily_anchor.py. Here: `build_7d_forecast` wires them into the schema,
and `GET /api/weather/dashboard` serves the new fields without breaking the old ones (the production
frontend keeps working until the frontend PR is deployed).
"""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient

from app.core.rate_limit import limiter
from app.services.dashboard_builder import build_7d_forecast, build_hourly_schema
from app.services.daily_anchor import ECMWF_KEY, GFS_KEY, with_calendar_day_rain, with_remaining_rain_probability
from app.services.openmeteo import DailyForecastDataExt, MultiModelDailyData
from tests.test_daily_anchor import _om
from tests.hourly_fixtures import AR, make_hourly
from tests.test_dashboard_integration import _hourly
from tests.test_dashboard import _make_current_response

pytestmark = pytest.mark.usefixtures("frozen_ar_today")

_N = 7

# Fields the production frontend reads today: none of them may disappear.
_LEGACY_DAY_FIELDS = {
    "date", "day_label", "day_label_long", "icon", "temp_max", "temp_min", "precip_prob",
    "precip_sum", "wind_speed_max", "wind_icon", "wind_intensity", "wind_dir_dominant_deg",
    "wind_dir_cardinal", "wind_shift", "weather_code", "snow_level_m", "convective_risk",
    "confidence_pct", "confidence_label",
}


@pytest.fixture(autouse=True)
def fresh_rate_limit():
    """/dashboard allows 30 req/min for the whole session; start and end with a clean budget."""
    limiter.reset()
    yield
    limiter.reset()


def _multi(gfs: DailyForecastDataExt | None, ecmwf: DailyForecastDataExt | None, *, ecmwf_first=False):
    pairs = [(GFS_KEY, gfs), (ECMWF_KEY, ecmwf)]
    if ecmwf_first:
        pairs.reverse()
    return MultiModelDailyData(
        models={key: data for key, data in pairs if data is not None},
        consensus_pct_per_day=[100.0] * _N,
        rain_consensus_per_day=["all_agree_dry"] * _N,
    )


def _entries(gfs, ecmwf, **kwargs):
    return build_7d_forecast(_multi(gfs, ecmwf, ecmwf_first=kwargs.pop("ecmwf_first", False)),
                             snow_level_m=None, **kwargs)


# ---------------------------------------------------------------------------
# build_7d_forecast
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("ecmwf_first", [False, True])
def test_row_follows_the_anchor_and_the_mean(ecmwf_first: bool) -> None:
    gfs = _om(temp_max=22.0, temp_min=10.0, precip_sum=0.0, wind=10.0, wind_dir=90.0, code=3)
    ecmwf = _om(temp_max=23.0, temp_min=11.0, precip_sum=16.0, precip_prob=75.0, wind=32.0,
                wind_dir=270.0, code=63)

    first = _entries(gfs, ecmwf, ecmwf_first=ecmwf_first)[0]

    assert (first.temp_max, first.temp_min) == (23, 11)
    assert isinstance(first.temp_max, int)
    assert first.precip_sum == 16.0
    assert first.precip_prob == 75.0
    assert first.wind_speed_max == 32.0
    assert first.wind_dir_dominant_deg == 270.0
    assert first.wind_dir_cardinal == "W"
    assert first.weather_code == 63
    assert first.icon == "rain"
    assert first.rain_disagreement is not None
    assert (first.rain_disagreement.gfs_mm, first.rain_disagreement.ecmwf_mm) == (0.0, 16.0)


def test_confidence_fields_are_deprecated_constants() -> None:
    entries = _entries(_om(precip_sum=0.0), _om(precip_sum=6.0))

    assert all(e.confidence_pct == 100 for e in entries)
    assert all(e.confidence_label == "ALTA" for e in entries)


def test_days_five_to_seven_are_a_trend_with_bands() -> None:
    entries = _entries(_om(), _om(precip_prob=45.0))

    assert [e.is_trend for e in entries] == [False, False, False, False, True, True, True]
    assert [e.rain_band for e in entries] == [None, None, None, None, "40-60", "40-60", "40-60"]


def test_each_day_carries_the_detail_of_both_models() -> None:
    entries = _entries(_om(temp_max=22.0, cloud=80.0), _om(temp_max=24.0, cloud=40.0))

    detail = entries[2].models
    assert (detail.gfs.temp_max, detail.ecmwf.temp_max) == (22, 24)
    assert (detail.gfs.cloud_cover_mean, detail.ecmwf.cloud_cover_mean) == (80.0, 40.0)


def test_selected_model_row_has_no_disagreement_but_keeps_both_details() -> None:
    gfs = _om(temp_max=20.0, precip_sum=0.0)
    ecmwf = _om(temp_max=25.0, precip_sum=16.0)

    first = _entries(gfs, ecmwf, selected_model="gfs")[0]

    assert first.temp_max == 20
    assert first.precip_sum == 0.0
    assert first.rain_disagreement is None
    assert first.models.gfs is not None and first.models.ecmwf is not None


def test_a_single_model_builds_the_week_without_mean_or_disagreement() -> None:
    entries = _entries(None, _om(temp_max=21.5, precip_sum=16.0))

    assert len(entries) == _N
    assert entries[0].temp_max == 22
    assert all(e.rain_disagreement is None for e in entries)
    assert entries[0].models.gfs is None


# ---------------------------------------------------------------------------
# GET /api/weather/dashboard
# ---------------------------------------------------------------------------

async def _get(client: AsyncClient, daily: MultiModelDailyData, query: str = ""):
    with (
        patch("app.routers.weather.aggregate_current", new_callable=AsyncMock,
              return_value=_make_current_response()),
        patch("app.routers.weather.get_multi_model_daily", new_callable=AsyncMock, return_value=daily),
        patch("app.routers.weather.get_hourly_forecast_ext", new_callable=AsyncMock,
              return_value=_hourly()),
    ):
        return await client.get(f"/api/weather/dashboard?lat=-31.4&lon=-64.2{query}")


@pytest.mark.asyncio
@pytest.mark.integration
async def test_dashboard_serves_the_new_contract_with_both_models(async_client: AsyncClient) -> None:
    gfs = _om(temp_max=22.0, temp_min=10.0, precip_sum=0.0, precip_prob=20.0, code=3)
    ecmwf = _om(temp_max=23.0, temp_min=11.0, precip_sum=16.0, precip_prob=80.0, code=63)

    response = await _get(async_client, _multi(gfs, ecmwf))

    assert response.status_code == 200
    data = response.json()
    assert data["forecast_models"] == ["gfs", "ecmwf"]
    day = data["forecast_7d"][0]
    assert _LEGACY_DAY_FIELDS <= set(day)
    assert day["temp_max"] == 23 and isinstance(day["temp_max"], int)
    assert day["temp_min"] == 11 and isinstance(day["temp_min"], int)
    assert day["precip_sum"] == 16.0
    assert day["rain_disagreement"] == {"gfs_mm": 0.0, "ecmwf_mm": 16.0}
    assert day["models"]["gfs"]["temp_max"] == 22
    assert day["models"]["ecmwf"]["precip_sum"] == 16.0
    assert day["is_trend"] is False and day["rain_band"] is None
    # deprecated, constant, so the old chip stays hidden
    assert day["confidence_pct"] == 100 and day["confidence_label"] == "ALTA"
    last = data["forecast_7d"][6]
    assert last["is_trend"] is True and last["rain_band"] == "60-100"


@pytest.mark.asyncio
@pytest.mark.integration
async def test_dashboard_anchor_does_not_depend_on_the_models_order(async_client: AsyncClient) -> None:
    gfs = _om(wind=10.0, wind_dir=90.0)
    ecmwf = _om(wind=32.0, wind_dir=270.0)

    gfs_first = (await _get(async_client, _multi(gfs, ecmwf))).json()["forecast_7d"][0]
    ecmwf_first = (await _get(async_client, _multi(gfs, ecmwf, ecmwf_first=True))).json()["forecast_7d"][0]

    assert gfs_first["wind_speed_max"] == 32.0
    assert gfs_first["wind_dir_cardinal"] == "W"
    assert gfs_first == ecmwf_first


@pytest.mark.asyncio
@pytest.mark.integration
async def test_dashboard_reports_the_missing_model(async_client: AsyncClient) -> None:
    only_ecmwf = (await _get(async_client, _multi(None, _om()))).json()
    only_gfs = (await _get(async_client, _multi(_om(), None))).json()

    assert only_ecmwf["forecast_models"] == ["ecmwf"]
    assert only_gfs["forecast_models"] == ["gfs"]
    assert only_gfs["forecast_7d"][0]["rain_disagreement"] is None


@pytest.mark.asyncio
@pytest.mark.integration
async def test_dashboard_selector_gfs_serves_the_gfs_row(async_client: AsyncClient) -> None:
    gfs = _om(temp_max=20.0, wind=10.0)
    ecmwf = _om(temp_max=25.0, wind=40.0)

    data = (await _get(async_client, _multi(gfs, ecmwf), "&model=gfs")).json()

    day = data["forecast_7d"][0]
    assert day["temp_max"] == 20
    assert day["wind_speed_max"] == 10.0
    assert day["rain_disagreement"] is None
    assert day["models"]["ecmwf"]["temp_max"] == 25
    assert data["forecast_models"] == ["gfs", "ecmwf"]


@pytest.mark.asyncio
@pytest.mark.integration
async def test_dashboard_selector_of_an_unavailable_model_falls_back(async_client: AsyncClient) -> None:
    data = (await _get(async_client, _multi(None, _om(temp_max=21.0)), "&model=gfs")).json()

    assert data["forecast_7d"][0]["temp_max"] == 21
    assert data["forecast_models"] == ["ecmwf"]


@pytest.mark.asyncio
@pytest.mark.integration
async def test_dashboard_sunrise_and_uv_come_from_the_ecmwf_anchor(async_client: AsyncClient) -> None:
    gfs = replace(_om(), uv_max=[1.0] * _N, sunrise=["2026-05-20T05:00"] * _N)
    ecmwf = replace(_om(), uv_max=[7.0] * _N, sunrise=["2026-05-20T07:00"] * _N)

    data = (await _get(async_client, _multi(gfs, ecmwf))).json()

    assert data["day_arc"]["sunrise"] == "2026-05-20T07:00"
    assert data["current"]["uv_index"] == 7.0


# ---------------------------------------------------------------------------
# Daily rain of ECMWF: the calendar day of its hourly series
# ---------------------------------------------------------------------------

_DAY0 = datetime(2026, 5, 20, tzinfo=AR)   # first date of `_om`


def _ecmwf_rain(hours: int = 48, **by_hour):
    return make_hourly(hours, start=_DAY0, **by_hour)


def test_the_row_adds_up_the_hours_of_its_own_date() -> None:
    """Open-Meteo closes ECMWF's daily amount at 21:00: rain at 22:00 went to the next day."""
    ecmwf_hourly = _ecmwf_rain(precipitations={10: 0.4, 22: 6.4, 24 + 8: 0.5})
    multi = _multi(_om(precip_sum=17.0), _om(precip_sum=0.6, code=63))

    today, tomorrow, uncovered, *_ = build_7d_forecast(
        with_calendar_day_rain(multi, ecmwf_hourly), snow_level_m=None
    )

    assert (today.precip_sum, today.models.ecmwf.precip_sum) == (6.8, 6.8)
    assert today.icon == "rain"
    assert today.rain_disagreement.ecmwf_mm == 6.8             # the same amount the row shows
    assert today.models.gfs.precip_sum == 17.0                 # GFS already sums the calendar day
    assert tomorrow.precip_sum == 0.5
    assert uncovered.precip_sum == 0.6                         # no hours for that date: Open-Meteo's amount
    assert multi.models[ECMWF_KEY].precip_sum == [0.6] * _N    # the cached object is not modified


@pytest.mark.parametrize(
    "ecmwf_hourly",
    [None, _ecmwf_rain(20, precipitations={3: 5.0}), _ecmwf_rain(24, precipitations={3: 5.0, 9: None})],
    ids=["no-series", "day-cut-short", "missing-hour"],
)
def test_an_incomplete_day_keeps_the_amount_of_open_meteo(ecmwf_hourly) -> None:
    multi = with_calendar_day_rain(_multi(_om(), _om(precip_sum=2.0)), ecmwf_hourly)

    assert multi.models[ECMWF_KEY].precip_sum == [2.0] * _N


def test_without_the_ecmwf_daily_model_nothing_changes() -> None:
    multi = _multi(_om(precip_sum=2.0), None)

    assert with_calendar_day_rain(multi, _ecmwf_rain(precipitations={3: 5.0})) == multi


# ---------------------------------------------------------------------------
# Icon of an hour slot: no drizzle drawn when the strip shows no rain
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("mm", "code", "cloud", "hour", "icon"),
    [
        (0.09, 51, 90.0, 15, "overcast"),                  # the reported case: drizzle without millimetres
        (0.1, 51, 40.0, 15, "partly-cloudy-day"),          # 0.1 is not shown as rain
        (0.09, 51, 10.0, 0, "clear-night"),
        (0.09, 51, 40.0, 0, "partly-cloudy-night"),
        (0.09, 61, 90.0, 15, "overcast"),                  # rain and showers follow the same rule
        (0.09, 80, 40.0, 15, "partly-cloudy-day"),
        (0.11, 51, 90.0, 15, "overcast-drizzle"),          # shown as "< 1 mm"
        (0.0, 95, 90.0, 15, "thunderstorms"),              # a storm keeps its icon
        (0.0, 71, 90.0, 15, "partly-cloudy-day-snow"),     # and so does snow
        (None, 51, 90.0, 15, "overcast-drizzle"),          # without an amount nothing is ruled out
    ],
)
def test_a_dry_slot_shows_the_sky_instead_of_drizzle(mm, code, cloud, hour, icon) -> None:
    rain = {hour: mm} if mm is not None else {i: None for i in range(24)}
    series = make_hourly(
        24, start=_DAY0, precipitations=rain, weather_codes={hour: code}, cloud_covers={hour: cloud}
    )

    slot = next(e for e in build_hourly_schema(series).entries if e.hour_label == f"{hour:02d}:00")

    assert slot.icon == icon
    assert slot.weather_code == code


# ---------------------------------------------------------------------------
# Today's rain probability: only the hours that are left
# ---------------------------------------------------------------------------

def _today_prob(probs: dict, hour: int, daily: float | None = 83.0, minute: int = 0):
    multi = _multi(_om(precip_prob=daily), _om(precip_prob=daily, code=63))
    hourly = make_hourly(48, start=_DAY0, precip_probs=probs)
    capped = with_remaining_rain_probability(multi, hourly, _DAY0.replace(hour=hour, minute=minute))
    return multi, build_7d_forecast(capped, snow_level_m=None)


@pytest.mark.parametrize(
    ("hour", "minute", "expected"),
    [
        (0, 0, 83.0),     # the peak is still ahead
        (2, 30, 83.0),    # the value of 02:00 covers until then; half an hour later it is still "now"
        (3, 0, 40.0),     # the peak has passed
        (9, 0, 12.0),
        (23, 30, 5.0),    # the last hour of the day is what is left
    ],
)
def test_today_takes_the_highest_probability_of_the_hours_left(hour, minute, expected) -> None:
    probs = {2: 83.0, 8: 40.0, 15: 12.0, 23: 5.0, 24 + 1: 90.0}

    multi, (today, tomorrow, *_) = _today_prob(probs, hour, minute=minute)

    assert today.precip_prob == today.models.ecmwf.precip_prob == today.models.gfs.precip_prob == expected
    assert tomorrow.precip_prob == 83.0                                   # other days keep the daily value
    assert multi.models[ECMWF_KEY].precip_prob_max == [83.0] * _N         # the cached object is not modified


@pytest.mark.parametrize(
    ("probs", "daily", "expected"),
    [
        ({15: 90.0}, 60.0, 60.0),                        # the hourly series never raises the daily value
        ({i: None for i in range(48)}, 83.0, 83.0),      # no hourly probability: the daily one stays
        ({15: 40.0}, None, None),                        # no daily probability: nothing is invented
    ],
)
def test_today_probability_only_goes_down(probs, daily, expected) -> None:
    _, (today, *_rest) = _today_prob(probs, 9, daily=daily)

    assert today.precip_prob == expected


@pytest.mark.asyncio
@pytest.mark.integration
async def test_dashboard_serves_the_probability_of_the_hours_left(async_client: AsyncClient) -> None:
    class _At9(datetime):
        @classmethod
        def now(cls, tz=None):
            return _DAY0.replace(hour=9).astimezone(tz)

    hourly = make_hourly(48, start=_DAY0, precip_probs={2: 83.0, 15: 40.0})
    with (
        patch("app.routers.weather.datetime", _At9),
        patch(f"{__name__}._hourly", return_value=hourly),
    ):
        data = (await _get(async_client, _multi(_om(precip_prob=83.0), _om(precip_prob=83.0)))).json()

    today, tomorrow, *_ = data["forecast_7d"]
    assert (today["precip_prob"], tomorrow["precip_prob"]) == (40.0, 83.0)
