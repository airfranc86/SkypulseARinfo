"""Router para el monitor de sismos — EMSC primario (red NSNA/INPRES), USGS fallback."""
from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Query, Request

from app.core.deadline import within
from app.core.params import LatParam, LonParam
from app.core.rate_limit import limiter
from app.schemas.earthquakes import EarthquakesResponse
from app.services.earthquakes import get_recent_earthquakes  # aggregator EMSC→USGS

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get(
    "/recent",
    response_model=EarthquakesResponse,
    summary="Sismos recientes en Argentina",
    description=(
        "Retorna sismos ≥ 2.0 registrados en el territorio argentino. "
        "Fuente primaria: EMSC (incluye red NSNA/INPRES con menor latencia). "
        "Fallback automático a USGS si EMSC no retorna datos."
    ),
)
@limiter.limit("30/minute")
async def get_recent(
    request: Request,
    lat: LatParam,
    lon: LonParam,
    radius_km: Annotated[
        float,
        Query(ge=50, le=2000, description="Radio de búsqueda en km (50–2000)"),
    ] = 500.0,
) -> EarthquakesResponse:
    logger.info("GET /earthquakes/recent lat=%.2f lon=%.2f radius=%.0f", lat, lon, radius_km)
    # No cached fallback: an empty list would read as "no earthquakes".
    return await within(
        "earthquakes", get_recent_earthquakes(lat, lon, radius_km), detail="earthquakes_unavailable",
    )
