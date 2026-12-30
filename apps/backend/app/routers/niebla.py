"""Router para visibilidad y condiciones de niebla.

GET /api/niebla?lat=...&lon=...

Estrategia de fuentes:
  Visibilidad actual (ahora):
    1. METAR del aeropuerto más cercano (AWC, dato real) si está a <= 20 km y tiene <= 90 min
    2. Open-Meteo (fallback si el METAR falla, está lejos o es viejo)

  Pronóstico horario 12h:
    1. TAF del aeropuerto más cercano (AWC, emitido por meteorólogos)
    2. Inferencia de niebla desde NWP (OM humedad/rocío/viento)
    3. Open-Meteo campo visibility (último recurso)

Este router solo junta las fuentes por la red y devuelve lo que arma `services/niebla.py` (el armado es puro y lo comparte
el asistente de Mora).
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Request, Response

from app.core.config import settings
from app.core.deadline import SourceTimeout, gather_within, mark_missing, unavailable
from app.core.params import LatParam, LonParam
from app.core.rate_limit import limiter
from app.schemas.niebla import NieblaResponse
from app.services import niebla as niebla_servicio
from app.services.openmeteo import (
    get_visibility_forecast,
    get_fog_inference_forecast,
    parse_fog_inference,
    parse_visibility_forecast,
    peek_niebla,
)
from app.services.reportes_aeronauticos import get_nearest_metar_visibility, get_nearest_taf_hourly
from app.services.reportes_aeronauticos.metar import peek_nearest_metar_visibility

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get(
    "",
    response_model=NieblaResponse,
    summary="Visibilidad actual (METAR) y pronóstico 12h de niebla",
)
@limiter.limit("30/minute")
async def get_niebla(
    request: Request,
    response: Response,
    lat: LatParam,
    lon: LonParam,
) -> NieblaResponse:
    """
    Visibilidad actual (metros) desde el METAR del aeropuerto argentino más cercano.
    Pronóstico horario 12h: TAF → inferencia OM → Open-Meteo campo visibility.
    Clasificación oficial METAR/SMN: Despejada (>= 10 km) / Buena (5–10 km) /
    Neblina o bruma (1–5 km) / Niebla (< 1 km).
    """
    logger.info("GET /api/niebla lat=%.4f lon=%.4f", lat, lon)

    # Todas las fuentes en paralelo, bajo un plazo total (core/deadline.py)
    gathered = await gather_within(
        settings.request_deadline_seconds,
        {
            "metar": get_nearest_metar_visibility(lat, lon),
            "visibility_forecast": get_visibility_forecast(lat, lon),
            "taf": get_nearest_taf_hourly(lat, lon, hours=12),
            "fog_forecast": get_fog_inference_forecast(lat, lon, hours=12),
        },
        fallbacks={
            "visibility_forecast": lambda: parse_visibility_forecast(peek_niebla(lat, lon)),
            "fog_forecast": lambda: parse_fog_inference(peek_niebla(lat, lon), 12),
        },
    )
    for value in gathered.values.values():
        if isinstance(value, BaseException) and not isinstance(value, SourceTimeout):
            raise value
    metar_result, vis, taf_slots, fog_slots = (
        None if isinstance(value, SourceTimeout) else value for value in gathered.values.values()
    )
    if metar_result is None:
        metar_result = peek_nearest_metar_visibility(lat, lon)  # estación y distancia, sin pedir nada

    respuesta = niebla_servicio.armar_niebla(metar_result, vis, taf_slots, fog_slots)
    # Necesitamos al menos alguna fuente de visibilidad actual
    if respuesta is None:
        raise unavailable("visibility_unavailable", *gathered.missing)
    mark_missing(response, gathered.missing)
    return respuesta
