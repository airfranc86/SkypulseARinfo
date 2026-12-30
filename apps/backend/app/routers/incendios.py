"""Router para riesgo de incendio forestal por ubicación.

GET /api/incendios?lat=...&lon=...

Fuente: estimación a partir del pronóstico horario de Open-Meteo (temperatura, humedad, viento y
lluvia). Open-Meteo no trae FWI, así que el puntaje siempre es una estimación (`is_estimated`).
Windy ya no interviene: la key del plan Testing devuelve datos mezclados al azar.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, Request, Response

from app.core.config import settings
from app.core.deadline import SourceTimeout, gather_within, mark_missing, unavailable
from app.core.params import LatParam, LonParam, SOURCE_OPENMETEO_FORECAST
from app.core.rate_limit import limiter
from app.schemas.incendios import FireDangerResponse, FireDangerSlot, RISK_COLOR_MAP
from app.schemas.weather import WeatherCurrentResponse
from app.services.fire_danger import (
    FireDangerEntry,
    closest_to_now,
    compute_fire_risk,
    fire_entries_from_hourly,
    get_fire_danger,
)
from app.services.hourly_series import peek_hourly_series
from app.services.weather_aggregator import aggregate_current, peek_current_weather

logger = logging.getLogger(__name__)

router = APIRouter()

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _build_response(
    entries: list[FireDangerEntry],
    current_weather: WeatherCurrentResponse | None,
) -> FireDangerResponse:
    """Construye FireDangerResponse a partir de la lista de entries."""
    if not entries:
        raise HTTPException(status_code=503, detail="fire_danger_unavailable")

    # La serie no está garantizada a empezar en "ahora" (la de Open-Meteo arranca a las 00:00 de hoy)
    # — recortamos desde el slot más cercano al momento actual en vez de asumir índice 0.
    # El frontend toma slots[0] como condiciones actuales, y el timeline debe
    # mostrar lo que viene, no horas que ya pasaron.
    closest = closest_to_now(entries)
    entries_from_now = entries[entries.index(closest):]

    slots = [
        FireDangerSlot(
            date=e.date,
            hour_label=e.hour_label,
            fwi=None,
            fire_risk_score=e.fire_risk_score,
            fire_risk_label=e.fire_risk_label,
            temp_c=e.temp_c,
            humidity=e.humidity,
            wind_kmh=e.wind_kmh,
            precip_mm=e.precip_mm,
            is_estimated=True,
        )
        for e in entries_from_now
    ]

    # El slot "actual" sale del pronóstico, que puede divergir de la temperatura real (reportado en
    # vivo con la serie de Windy: 10°C mostrados con 26°C reales) — reemplazamos temp/humedad/viento
    # del slot actual por el "ahora" de aggregate_current (hoy Open-Meteo, un análisis de modelo; el
    # SMN solo si smn_enabled; la misma fuente que usa el resto de la app) cuando está disponible, y
    # recalculamos el puntaje con esos valores: mostrar
    # una temperatura real junto a un puntaje calculado con datos de pronóstico distintos sería más
    # confuso, no menos. Si aggregate_current falla, seguimos con los valores del pronóstico sin más
    # (fail-open, mismo criterio que el resto del proyecto).
    first = slots[0]
    if current_weather is not None and current_weather.temp_c is not None:
        new_score, new_label = compute_fire_risk(
            current_weather.temp_c,
            current_weather.humidity,
            current_weather.wind_speed_kmh,
            current_weather.precip_1h_mm,
        )
        slots = [
            first.model_copy(update={
                "temp_c": current_weather.temp_c,
                "humidity": current_weather.humidity,
                "wind_kmh": current_weather.wind_speed_kmh,
                "precip_mm": current_weather.precip_1h_mm,
                "fire_risk_score": new_score,
                "fire_risk_label": new_label,
            }),
            *slots[1:],
        ]

    current = slots[0]
    peak = max(slots, key=lambda s: s.fire_risk_score)

    return FireDangerResponse(
        slots=slots,
        current_score=current.fire_risk_score,
        current_label=current.fire_risk_label,
        current_color=RISK_COLOR_MAP.get(current.fire_risk_label, "#f0a030"),
        peak_score=peak.fire_risk_score,
        peak_label=peak.fire_risk_label,
        peak_hour_label=f"{peak.date} {peak.hour_label}",
        source=SOURCE_OPENMETEO_FORECAST,
        is_estimated=True,
    )


def _cached_fire_danger(lat: float, lon: float) -> list[FireDangerEntry] | None:
    om = peek_hourly_series(lat, lon)
    return fire_entries_from_hourly(om) if om is not None else None


# ---------------------------------------------------------------------------
# Endpoint
# ---------------------------------------------------------------------------

@router.get(
    "",
    response_model=FireDangerResponse,
    summary="Riesgo de incendio forestal por ubicación",
)
@limiter.limit("30/minute")
async def get_incendios(
    request: Request,
    response: Response,
    lat: LatParam,
    lon: LonParam,
) -> FireDangerResponse:
    """
    Pronóstico de riesgo de incendio forestal.

    Datos: estimación desde el pronóstico horario de Open-Meteo (temp, humedad, viento, precip).
    """
    logger.info("GET /api/incendios lat=%.2f lon=%.2f", lat, lon)

    # aggregate_current (hoy Open-Meteo) en paralelo al fetch del pronóstico — solo se usa para
    # reemplazar temp/humedad/viento del slot "actual" por el "ahora"; si falla, no debe
    # tumbar el endpoint (el pronóstico solo ya alcanza para responder, aunque con una temperatura
    # menos precisa).
    gathered = await gather_within(
        settings.request_deadline_seconds,
        {"hourly_forecast": get_fire_danger(lat, lon), "current": aggregate_current(lat, lon)},
        fallbacks={
            "hourly_forecast": lambda: _cached_fire_danger(lat, lon),
            "current": lambda: peek_current_weather(lat, lon),
        },
    )
    fire_result, current_result = gathered.values.values()

    if isinstance(fire_result, SourceTimeout):
        raise unavailable("fire_danger_unavailable", *gathered.missing)
    mark_missing(response, gathered.missing)

    if isinstance(fire_result, BaseException):
        logger.error("get_fire_danger failed: %s", fire_result)
        raise HTTPException(status_code=503, detail="fire_danger_unavailable")

    current_weather: WeatherCurrentResponse | None
    if isinstance(current_result, BaseException):
        logger.warning(
            "aggregate_current failed in /incendios — usando condiciones actuales del pronóstico: %s",
            current_result,
        )
        current_weather = None
    else:
        current_weather = current_result

    return _build_response(fire_result, current_weather)
