"""Router para datos meteorológicos actuales y dashboard completo.

Fuentes del dashboard:
    1. SMN — observación actual (vía `aggregate_current`).
    1b. METAR del aeropuerto más cercano (AWC) — el `current` del dashboard lo usa como observación si
       el aeropuerto está a ≤ 30 km y el dato tiene ≤ 90 min; si no, queda Open-Meteo con el motivo
       (FRA-320, ver services/current_blend.py). Si el METAR o la mezcla fallan, se sirve el modelo.
    2. Open-Meteo — todo el pronóstico: diario multi-modelo (GFS + ECMWF) y horario (lluvia,
       probabilidad, ráfagas, CAPE, 850 hPa, weather_code, uv, sunrise/sunset). El horario sale de
       best_match con la lluvia, el viento (velocidad, ráfagas, dirección), el weather_code y el CAPE
       superpuestos desde ECMWF, igual que las filas de 7 días (FRA-363); si ECMWF falla, queda
       best_match solo. Las herramientas y el riesgo de incendios leen la misma mezcla
       (services/hourly_series.py).
    Windy ya no es fuente de nada: la key del plan Testing devolvía los datos mezclados al azar (ver
    CLAUDE.md). Si Open-Meteo diario falla no hay pronóstico: se responde 503 en vez de mostrar datos
    que no son.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query, Request, Response
from typing import Literal

from app.core import usage_counter
from app.core.config import settings
from app.core.deadline import gather_within, mark_missing, unavailable, within
from app.core.params import LatParam, LonParam, SOURCE_OPENMETEO_FORECAST
from app.core.rate_limit import limiter
from app.schemas.weather import (
    CurrentDetailedSchema,
    DayArcSchema,
    MoonPhaseSchema,
    WeatherCurrentResponse,
    WeatherDashboardResponse,
)
from app.services.current_blend import blend_current
from app.services.daily_anchor import (
    available_model_names,
    select_models,
    with_calendar_day_rain,
    with_remaining_rain_probability,
)
from app.services.dashboard_builder import (
    AR_TZ,
    build_7d_forecast,
    build_hourly_schema,
    build_rain_forecast,
    current_from_forecast,
    current_observed_at,
    model_current_gust,
    model_precip_current_hour,
)
from app.services.metar_observation import MetarSelection, get_nearest_metar_observation
from app.services.hourly_slots import at, current_temp_850
from app.services.weather_aggregator import aggregate_current, peek_current_weather
from app.services.hourly_series import overlay_ecmwf
from app.services.openmeteo import (
    DASHBOARD_HOURLY_DAYS,
    get_current as get_openmeteo_current,
    get_multi_model_daily,
    get_hourly_forecast_ecmwf,
    get_hourly_forecast_ext,
    oldest_forecast_fetched_at,
    peek_hourly_forecast_ecmwf,
    peek_hourly_forecast_ext,
    peek_multi_model_daily,
    DailyForecastDataExt,
    HourlyForecastExt,
)
from app.utils.moon_phase import compute_moon_phase, compute_moon_position
from app.utils.wind import wind_icon_code, wind_intensity_tier
from app.utils.wmo_codes import describe_wmo, icon_from_description_es

logger = logging.getLogger(__name__)

router = APIRouter()

# ---------------------------------------------------------------------------
# Timezone helpers — Open-Meteo devuelve strings ISO naive en hora local
# Argentina (UTC-3). El servidor corre en UTC, así que hay que adjuntar la
# tzinfo correcta ANTES de llamar a astimezone. AR_TZ vive en dashboard_builder
# (también la necesita para armar sunrise/sunset sintético y el 7d forecast).
# ---------------------------------------------------------------------------


def _parse_ar_dt(s: str) -> datetime:
    """Convierte un string ISO naive (hora local Argentina, UTC-3) a datetime UTC-aware."""
    naive = datetime.fromisoformat(s)
    return naive.replace(tzinfo=AR_TZ).astimezone(timezone.utc)


# ---------------------------------------------------------------------------
# GET /current
# ---------------------------------------------------------------------------

@router.get(
    "/current",
    response_model=WeatherCurrentResponse,
    summary="Condiciones meteorológicas actuales",
    description=(
        "Retorna las condiciones actuales para las coordenadas dadas. "
        "Hoy sale de Open-Meteo (un análisis de modelo, no una observación). El SMN está "
        "desactivado por defecto porque su feed está congelado desde 2022; se reactiva con "
        "SMN_ENABLED y, si falla, se usa Open-Meteo. La respuesta indica la fuente en meta.source."
    ),
)
@limiter.limit("30/minute")
async def get_current_weather(
    request: Request,
    lat: LatParam,
    lon: LonParam,
) -> WeatherCurrentResponse:
    logger.info("GET /current lat=%.2f lon=%.2f", lat, lon)
    return await within(
        "current", aggregate_current(lat, lon),
        detail="all_sources_unavailable", fallback=lambda: peek_current_weather(lat, lon),
    )


# ---------------------------------------------------------------------------
# GET /dashboard
# ---------------------------------------------------------------------------

@router.get(
    "/dashboard",
    response_model=WeatherDashboardResponse,
    summary="Dashboard meteorológico completo",
    description=(
        "Retorna condiciones actuales (SMN), pronóstico horario de 7 días en franjas de 3 h, "
        "pronóstico diario de 7 días, fase lunar, arco solar y pronóstico de lluvia. "
        "Todo el pronóstico sale de Open-Meteo. "
        "El parámetro `model` permite seleccionar GFS, ECMWF o el consenso multi-modelo "
        "(ECMWF ancla la lluvia, el viento y el ícono; la temperatura es la media entera). "
        "`forecast_models` lista los modelos que aportaron."
    ),
)
@limiter.limit("30/minute")
async def get_dashboard(
    request: Request,
    response: Response,
    lat: LatParam,
    lon: LonParam,
    model: Literal['gfs', 'ecmwf', 'consensus'] = Query(default='consensus'),
) -> WeatherDashboardResponse:
    logger.info("GET /dashboard lat=%.2f lon=%.2f", lat, lon)

    now = datetime.now(timezone.utc)

    # Fetch en paralelo:
    #   - current (SMN/OM): bloqueante.
    #   - multi-model Open-Meteo diario: bloqueante — provee el pronóstico, weather_code, uv,
    #     sunrise y sunset.
    #   - Open-Meteo horario (best_match): best-effort — sin él la tira horaria queda vacía.
    #   - Open-Meteo horario ECMWF: best-effort — lidera lluvia, viento, weather_code y CAPE de la tira;
    #     si falla se sirve best_match solo (FRA-363).
    #   - METAR del aeropuerto más cercano: best-effort, timeout corto (FRA-320).
    #   - Open-Meteo `current` (solo la ráfaga): best-effort; comparte la caché single-flight con
    #     `aggregate_current`, así que no suma un request a Open-Meteo.
    # Plazo total (core/deadline.py): lo que no llegó se reemplaza por la copia en caché o queda como faltante.
    gathered = await gather_within(
        settings.request_deadline_seconds,
        {
            "current": aggregate_current(lat, lon),
            "daily_forecast": get_multi_model_daily(lat, lon, days=7),
            "hourly_forecast": get_hourly_forecast_ext(lat, lon, days=DASHBOARD_HOURLY_DAYS),
            "hourly_forecast_ecmwf": get_hourly_forecast_ecmwf(lat, lon, days=DASHBOARD_HOURLY_DAYS),
            "metar": get_nearest_metar_observation(lat, lon),
            "current_gust": get_openmeteo_current(lat, lon),
        },
        fallbacks={
            "current": lambda: peek_current_weather(lat, lon),
            "daily_forecast": lambda: peek_multi_model_daily(lat, lon, days=7),
            "hourly_forecast": lambda: peek_hourly_forecast_ext(lat, lon, days=DASHBOARD_HOURLY_DAYS),
            "hourly_forecast_ecmwf": lambda: peek_hourly_forecast_ecmwf(lat, lon, days=DASHBOARD_HOURLY_DAYS),
        },
    )
    current, daily_multi, om_hourly, om_hourly_ecmwf, metar, om_current = gathered.values.values()

    # Serie horaria del dashboard: best_match con ECMWF encima. Todo lo que sigue la consume ya mezclada
    # (tira, lluvia de hoy, riesgo convectivo, lluvia actual del METAR, 850 hPa).
    om_hourly_data: HourlyForecastExt | None = overlay_ecmwf(
        om_hourly if not isinstance(om_hourly, Exception) else None,
        om_hourly_ecmwf,
    )

    # current es obligatorio, pero si Open-Meteo `current` no respondió (429 tras un arranque en frío,
    # caída) el "ahora" sale de la hora más cercana del pronóstico horario guardado, marcado como
    # viejo y con su antigüedad real, en vez de un 503 (FRA-468).
    from_forecast = False
    if isinstance(current, Exception):
        fallback = current_from_forecast(lat, lon, om_hourly_data, now)
        if fallback is None:
            logger.error("aggregate_current falló en /dashboard y no hay pronóstico horario: %s", current)
            raise unavailable("current_unavailable", *gathered.missing)
        logger.warning(
            "aggregate_current falló en /dashboard (%s): el ahora sale del pronóstico de %s",
            current, fallback.meta.fetched_at,
        )
        usage_counter.record("dashboard_current_from_forecast")
        current = fallback
        from_forecast = True

    # Sin el pronóstico diario no hay dashboard: antes se sintetizaba desde Windy, pero esos datos
    # vienen mezclados al azar. Un error honesto vale más que un pronóstico falso.
    if isinstance(daily_multi, Exception) or daily_multi is None:
        logger.error("get_multi_model_daily falló — sin datos para armar el dashboard: %s", daily_multi)
        raise unavailable("forecast_unavailable", *gathered.missing)

    # Referencia: el ancla ECMWF (GFS si falta), elegida por clave y no por posición, para
    # sunrise/sunset/daylight y UV (FRA-322).
    ref_daily: DailyForecastDataExt = select_models(daily_multi.models, "consensus").anchor
    # Índice de hoy en la serie diaria. Con una copia guardada que cruzó la medianoche, [0] ya es ayer.
    today_idx = _today_index(ref_daily.dates, now)

    # =========================================================================
    # Determinar is_day con sunrise/sunset del pronóstico
    # =========================================================================
    sunrise_today = at(ref_daily.sunrise, today_idx) or ""
    sunset_today = at(ref_daily.sunset, today_idx) or ""
    is_day_now = True

    try:
        sr_utc = _parse_ar_dt(sunrise_today)
        ss_utc = _parse_ar_dt(sunset_today)
        is_day_now = sr_utc <= now <= ss_utc
    except Exception as exc:
        logger.warning("_parse_ar_dt sunrise/sunset failed: %s", exc)

    # =========================================================================
    # CurrentDetailedSchema
    # =========================================================================
    weather_code_current = _get_weather_code_from_current(current)
    wmo_desc, icon = describe_wmo(weather_code_current, is_day_now, current.cloud_cover)
    # Prefer the original source description (SMN text / OM derived).
    # Fall back to WMO-derived only when the source has no description.
    desc = current.description or wmo_desc
    # SMN provides Spanish text but no weather_code, so describe_wmo(None) returns
    # the 'clear-day' fallback and contradicts the text. Derive the icon from the
    # text instead so "Cubierto" no longer shows a sunny icon.
    if weather_code_current is None and current.description:
        icon_from_text = icon_from_description_es(current.description, is_day_now)
        if icon_from_text is not None:
            icon = icon_from_text

    # UV: del primer día del pronóstico (Open-Meteo, único origen disponible)
    uv_index = at(ref_daily.uv_max, today_idx)

    current_detailed = CurrentDetailedSchema(
        temp_c=current.temp_c,
        feels_like_c=current.feels_like_c,
        humidity=current.humidity,
        wind_speed_kmh=current.wind_speed_kmh,
        wind_dir_deg=current.wind_dir_deg,
        wind_dir_cardinal=current.wind_dir_cardinal,
        uv_index=uv_index,
        description=desc,
        icon=icon,
        is_day=is_day_now,
        source=current.meta.source,
        observed_at=current_observed_at(current),
        wind_icon=wind_icon_code(current.wind_speed_kmh),
        wind_intensity=wind_intensity_tier(current.wind_speed_kmh),
        stale=current.meta.stale,
        wind_gust_kmh=model_current_gust(current, om_current),
        from_forecast=from_forecast,
    )
    current_detailed = _blend_with_metar(
        current_detailed, current, metar,
        model_precip_1h_mm=model_precip_current_hour(om_hourly_data, now),
        now=now,
    )

    # =========================================================================
    # DayArcSchema
    # =========================================================================
    daylight_today = at(ref_daily.daylight_seconds, today_idx)
    daylight_sec = float(daylight_today) if daylight_today is not None else 0.0
    _h_total = int(daylight_sec // 3600)
    _m_total = int((daylight_sec % 3600) // 60)
    daylight_label = f"{_h_total}h {_m_total:02d}m de luz"

    position_pct = 0.5
    try:
        sr_dt2 = _parse_ar_dt(sunrise_today)
        ss_dt2 = _parse_ar_dt(sunset_today)
        total_sec = (ss_dt2 - sr_dt2).total_seconds()
        elapsed_sec = (now - sr_dt2).total_seconds()
        if total_sec > 0:
            position_pct = max(0.0, min(1.0, elapsed_sec / total_sec))

        if now < sr_dt2:
            secs_to_sr = (sr_dt2 - now).total_seconds()
            h = int(secs_to_sr // 3600)
            m = int((secs_to_sr % 3600) // 60)
            daylight_label = f"Sale en {h}h {m:02d}m" if h > 0 else f"Sale en {m}m"
        elif now < ss_dt2:
            remaining = (ss_dt2 - now).total_seconds()
            h = int(remaining // 3600)
            m = int((remaining % 3600) // 60)
            daylight_label = f"Quedan {h}h {m:02d}m de luz" if h > 0 else f"Quedan {m}m de luz"
        else:
            # Es de noche (post-sunset). Mostrar cuánto falta para el amanecer.
            # El índice siguiente al de hoy en el pronóstico diario es el sunrise de mañana.
            tomorrow_sr_str = at(ref_daily.sunrise, today_idx + 1)
            if tomorrow_sr_str:
                try:
                    sr_tomorrow = _parse_ar_dt(tomorrow_sr_str)
                    secs_to_dawn = (sr_tomorrow - now).total_seconds()
                    if secs_to_dawn > 0:
                        _hd = int(secs_to_dawn // 3600)
                        _md = int((secs_to_dawn % 3600) // 60)
                        daylight_label = (
                            f"Amanece en {_hd}h {_md:02d}m" if _hd > 0 else f"Amanece en {_md}m"
                        )
                    else:
                        daylight_label = f"Hoy: {_h_total}h {_m_total:02d}m de luz"
                except Exception as exc:
                    logger.warning("_parse_ar_dt tomorrow sunrise failed: %s", exc)
                    daylight_label = f"Hoy: {_h_total}h {_m_total:02d}m de luz"
            else:
                daylight_label = f"Hoy: {_h_total}h {_m_total:02d}m de luz"
    except Exception as exc:
        logger.warning("DayArc calculation failed: %s", exc)

    day_arc = DayArcSchema(
        sunrise=sunrise_today,
        sunset=sunset_today,
        current_position_pct=position_pct,
        daylight_label=daylight_label,
        is_day=is_day_now,
    )

    # =========================================================================
    # MoonPhaseSchema
    # =========================================================================
    moon = compute_moon_phase(now)
    moon_pos = compute_moon_position(now, lat, lon)
    moon_schema = MoonPhaseSchema(
        name=moon.name,
        illumination=moon.illumination,
        icon=moon.icon,
        position_pct=moon_pos.position_pct,
        moonrise_label=moon_pos.moonrise_label,
        moonset_label=moon_pos.moonset_label,
        is_above_horizon=moon_pos.is_above_horizon,
    )

    # =========================================================================
    # Snow level — compute_cota_de_nieve
    # =========================================================================
    snow_level_m: float | None = None
    try:
        from app.services.calculators import compute_cota_de_nieve
        if current.temp_c is not None:
            snow_result = compute_cota_de_nieve(
                temp_c=current.temp_c,
                station_altitude_m=500.0,   # altitud genérica; mejorable con elevation API
                # Temperatura a 850 hPa de la hora en curso (Open-Meteo); sin dato, solo los otros métodos.
                temp_850_hpa=current_temp_850(om_hourly_data, now),
            )
            snow_level_m = snow_result.average_m
    except Exception as exc:
        logger.warning("compute_cota_de_nieve falló en /dashboard: %s", exc)

    # =========================================================================
    # RainForecastSchema — lluvia de las próximas 24 h desde Open-Meteo
    # =========================================================================
    rain_today = build_rain_forecast(om_hourly=om_hourly_data, current=current, now=now)

    # =========================================================================
    # HourlyConsensusSchema — franjas de 3 h desde Open-Meteo
    # =========================================================================
    hourly_schema = build_hourly_schema(om_hourly_data)

    # =========================================================================
    # 7-day forecast — todo Open-Meteo (el CAPE horario da el riesgo convectivo de cada día)
    # =========================================================================
    # La lluvia diaria de ECMWF, sumada de las 24 horas de su fecha: la misma que muestran las herramientas.
    daily_rain = with_calendar_day_rain(
        # Si quedó best_match solo, `overlay_ecmwf` devuelve ese mismo objeto: esa lluvia no es de ECMWF.
        daily_multi, om_hourly_data if om_hourly_data is not om_hourly else None
    )
    forecast_7d = build_7d_forecast(
        daily_multi=with_remaining_rain_probability(daily_rain, om_hourly_data, now),
        snow_level_m=snow_level_m,
        selected_model=model,
        om_hourly=om_hourly_data,
    )

    # Open-Meteo es la única fuente de pronóstico: no hay estado por fuente que informar. Lo único que
    # degrada la respuesta es una observación vieja. (Cuando se migre a WRF-SMN, FRA-122 fase D, se
    # sumará esa fuente — no se fabrica un valor para ella.)
    degraded = current.meta.stale

    mark_missing(response, gathered.missing)
    return WeatherDashboardResponse(
        missing_sources=gathered.missing,
        location={"lat": lat, "lon": lon, "city": None},
        current=current_detailed,
        day_arc=day_arc,
        moon_phase=moon_schema,
        snow_level_m=snow_level_m,
        rain_today=rain_today,
        hourly=hourly_schema,
        forecast_7d=forecast_7d,
        forecast_models=available_model_names(daily_multi.models),
        fetched_at=now,
        forecast_fetched_at=oldest_forecast_fetched_at(
            *(daily.fetched_at for daily in daily_multi.models.values()),
            # La serie horaria ya viene mezclada: su fecha es la más vieja entre best_match y ECMWF,
            # y solo cuenta ECMWF si de verdad se superpuso.
            om_hourly_data.fetched_at if om_hourly_data is not None else None,
        ),
        forecast_source=SOURCE_OPENMETEO_FORECAST,
        degraded=degraded,
    )


# ---------------------------------------------------------------------------
# Helpers privados
# ---------------------------------------------------------------------------

def _today_index(dates: list[str], now: datetime) -> int:
    """Índice de hoy (hora argentina) en las fechas ISO del pronóstico diario; 0 si no aparece."""
    today = now.astimezone(AR_TZ).date().isoformat()
    try:
        return dates.index(today)
    except ValueError:
        return 0


def _get_weather_code_from_current(current: WeatherCurrentResponse) -> int | None:
    """SMN no provee weather_code; retorna None para que describe_wmo use fallback."""
    return getattr(current, "weather_code", None)


def _blend_with_metar(
    base: CurrentDetailedSchema,
    current: WeatherCurrentResponse,
    metar: object,
    *,
    model_precip_1h_mm: float | None,
    now: datetime,
) -> CurrentDetailedSchema:
    """Mezcla el METAR cercano con el `current` del modelo (FRA-320). Nunca rompe el dashboard.

    Una observación SMN (si se reactiva) se respeta tal cual: el METAR solo reemplaza al modelo.
    """
    if current.meta.source != "openmeteo":
        return base
    if not isinstance(metar, MetarSelection):
        logger.warning("METAR del aeropuerto cercano falló en /dashboard: %r", metar)
        return base.model_copy(update={"source_reason": "metar_unavailable"})
    try:
        return blend_current(
            base, metar,
            model_precip_1h_mm=model_precip_1h_mm,
            model_weather_code=_get_weather_code_from_current(current),
            now=now,
        )
    except Exception as exc:
        logger.error("blend_current falló en /dashboard — se sirve el modelo: %r", exc)
        return base
