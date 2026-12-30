"""La serie horaria que ve toda la app: best_match con los campos que lidera ECMWF superpuestos.

Previsión, las herramientas y el riesgo de incendios leen esta misma serie, así que la lluvia, el viento, el
código de tiempo y el CAPE de una hora son los mismos en todas las páginas. Qué campo sale de qué modelo está en
`openmeteo.merge_hourly_ecmwf`. El asistente arma la misma serie leyendo solo la caché (`asistente/fuentes_cache.py`).
"""
from __future__ import annotations

import asyncio
import logging

from app.core import usage_counter
from app.services.openmeteo import (
    DASHBOARD_HOURLY_DAYS,
    HourlyForecastExt,
    get_hourly_forecast_ecmwf,
    get_hourly_forecast_ext,
    merge_hourly_ecmwf,
    peek_hourly_forecast_ecmwf,
    peek_hourly_forecast_ext,
)

logger = logging.getLogger(__name__)


def overlay_ecmwf(
    base: HourlyForecastExt | None,
    ecmwf: HourlyForecastExt | BaseException | None,
) -> HourlyForecastExt | None:
    """`base` (best_match) con los campos de ECMWF superpuestos.

    Sin ECMWF (None, excepción, o una mezcla que falle) devuelve `base` tal cual. Ese respaldo se
    registra y se cuenta (sin datos del usuario). Sin `base` no hay serie: no se arma una solo con ECMWF.
    """
    if base is None:
        return None
    if isinstance(ecmwf, BaseException):
        reason = "error"
    elif ecmwf is None:
        reason = "unavailable"
    else:
        try:
            return merge_hourly_ecmwf(base, ecmwf)
        except Exception as exc:
            logger.warning("merge_hourly_ecmwf falló: %r", exc)
            reason = "merge_error"
    logger.info("hourly_ecmwf_fallback reason=%s", reason)
    usage_counter.record("open_meteo_hourly_ecmwf_fallback")
    return base


async def get_hourly_series(lat: float, lon: float) -> HourlyForecastExt | None:
    """La serie de 7 días mezclada; None si best_match no llegó. Comparte la caché con el dashboard."""
    base, ecmwf = await asyncio.gather(
        get_hourly_forecast_ext(lat, lon, days=DASHBOARD_HOURLY_DAYS),
        get_hourly_forecast_ecmwf(lat, lon, days=DASHBOARD_HOURLY_DAYS),
        return_exceptions=True,
    )
    if isinstance(base, BaseException):
        raise base
    return overlay_ecmwf(base, ecmwf)


def peek_hourly_series(lat: float, lon: float) -> HourlyForecastExt | None:
    """`get_hourly_series` with what the cache already has, asking nobody. None without a best_match copy."""
    return overlay_ecmwf(peek_hourly_forecast_ext(lat, lon), peek_hourly_forecast_ecmwf(lat, lon))
