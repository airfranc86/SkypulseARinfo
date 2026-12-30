"""Router para METAR/TAF via CheckWX API.

GET /api/metar?icao=SAEZ           → METAR decodificado
GET /api/metar?icao=SAEZ&type=taf  → TAF raw
GET /api/metar/nearest?lat=&lon=   → aeropuerto AR más cercano (lookup puro, sin red)

⚠ No llamar CheckWX directamente desde aquí — usar services/checkwx.py.
"""
from __future__ import annotations

import logging
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request

from app.core.config import settings
from app.core.deadline import within
from app.core.counter import seconds_until_next_cycle
from app.core.params import LatParam, LonParam
from app.core.rate_limit import client_key, limiter
from app.schemas.metar import NearestAirportResponse
from app.services import checkwx as checkwx_svc
from app.services.reportes_aeronauticos.aeropuertos import (
    nearest_airport_with_distance,
    normalize_icao,
)

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/nearest", summary="Aeropuerto argentino más cercano (para precargar METAR)")
@limiter.limit("30/minute")
async def get_nearest_airport(
    request: Request,
    lat: LatParam,
    lon: LonParam,
) -> NearestAirportResponse:
    """Lookup puro sobre la lista local de aeropuertos: no llama a CheckWX, AWC ni Open-Meteo."""
    airport, distance_km = nearest_airport_with_distance(lat, lon)
    return NearestAirportResponse(
        icao=airport.icao,
        name=airport.name,
        lat=airport.lat,
        lon=airport.lon,
        distance_km=round(distance_km, 1),
    )


@router.get("", summary="METAR y TAF via CheckWX")
@limiter.limit("20/minute")
async def get_metar(
    request: Request,
    icao: Annotated[str, Query(min_length=4, max_length=4, description="Código ICAO de 4 letras")],
    type: Annotated[str, Query(pattern="^(metar|taf)$")] = "metar",
) -> Any:
    if not settings.checkwx_api_key:
        raise HTTPException(status_code=503, detail="checkwx_not_configured")

    code = normalize_icao(icao)
    if code is None:
        raise HTTPException(status_code=422, detail="invalid_icao")

    try:
        return await within(
            "checkwx",
            checkwx_svc.fetch_metar(code, kind=type, client=client_key(request)),
            detail="metar_unavailable",
        )
    except checkwx_svc.CheckWXQuotaExceededError as exc:
        retry_after = seconds_until_next_cycle()
        raise HTTPException(
            status_code=429,
            detail={
                "error": "metar_quota_exceeded",
                "message": "Cuota diaria de METAR agotada",
                "cycle": exc.cycle,
                "limit": settings.checkwx_daily_limit,
                "retry_after": retry_after,
            },
            headers={"Retry-After": str(retry_after)},
        )
    except checkwx_svc.CheckWXBusyError as exc:
        raise HTTPException(
            status_code=429,
            detail={
                "error": "metar_busy",
                "message": "Demasiadas consultas nuevas de METAR en este momento",
                "limit_per_minute": settings.checkwx_new_calls_per_minute,
                "retry_after": exc.retry_after,
            },
            headers={"Retry-After": str(exc.retry_after)},
        )
    except checkwx_svc.CheckWXUnavailableError as exc:
        # A failure remembered by the service says how long it will be remembered; a fresh one does not.
        headers = {"Retry-After": str(exc.retry_after)} if exc.retry_after else None
        raise HTTPException(status_code=503, detail="metar_unavailable", headers=headers)
