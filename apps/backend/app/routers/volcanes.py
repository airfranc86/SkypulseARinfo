"""Router para el monitor de volcanes — datos OAVV SEGEMAR."""
from __future__ import annotations

import logging

from fastapi import APIRouter, Request, Response

from app.core.deadline import mark_missing, within
from app.core.rate_limit import limiter
from app.schemas.volcanes import VolcanesResponse
from app.services.oavv import get_volcanes, peek_volcanes

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get(
    "",
    response_model=VolcanesResponse,
    summary="Estado de alerta volcánica en Argentina",
    description=(
        "Retorna el nivel de alerta actual (verde/amarillo/naranja/rojo) de los "
        "10 volcanes monitoreados por el OAVV-SEGEMAR, con coordenadas y link "
        "al portal oficial. Si la imagen de un volcán no se puede descargar o "
        "interpretar, ese volcán viene en 'sin_datos' y `available` es false; "
        "`total` y `has_active_alert` cuentan solo volcanes con dato. Caché de "
        "2 horas (60 s si falta algún volcán)."
    ),
)
@limiter.limit("30/minute")
async def get_volcanes_status(request: Request, response: Response) -> VolcanesResponse:
    logger.info("GET /volcanes")
    result = await within(
        "oavv", get_volcanes(), detail="volcanoes_unavailable", fallback=peek_volcanes,
    )
    if not result.available:
        mark_missing(response, ["oavv"])
    return result
