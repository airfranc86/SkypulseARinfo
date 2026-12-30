"""Router for the official SMN alerts (open CAP feed, CC BY 4.0) — see services/smn_alertas.py."""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, Response

from app.core.deadline import mark_missing, within
from app.core.rate_limit import limiter
from app.schemas.smn_alertas import SmnAlertasResponse
from app.services.smn_alertas import filtrar_por_area, get_smn_alertas, peek_smn_alertas

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get(
    "",
    response_model=SmnAlertasResponse,
    summary="Alertas meteorológicas oficiales del SMN",
    description=(
        "Retorna los avisos y alertas vigentes publicados por el SMN en su feed CAP "
        "oficial (datos abiertos, CC BY 4.0). Con `lat` y `lon` devuelve solo los avisos "
        "cuya área contiene ese punto; sin ellos, todos los avisos del país. Los avisos "
        "traen `area` (descripción y códigos CAP; null si el SMN no los informa) y el "
        "parámetro `area` filtra por texto de esa descripción. Los avisos "
        "vencidos se descartan y los que empiezan más tarde se incluyen. "
        "`available=false` indica que no se pudo verificar el feed del SMN — no que no "
        "haya alertas — y viene con la lista vacía. Caché de 30 minutos."
    ),
)
@limiter.limit("30/minute")
async def get_alertas_smn(
    request: Request,
    response: Response,
    lat: Annotated[
        float | None, Query(ge=-90, le=90, description="Latitud del punto a consultar")
    ] = None,
    lon: Annotated[
        float | None,
        Query(ge=-180, le=180, description="Longitud del punto a consultar"),
    ] = None,
    area: Annotated[
        str | None,
        Query(
            max_length=100,
            description=(
                "Filtra por texto en la descripción del área del aviso (sin distinguir "
                "mayúsculas ni tildes). Los avisos sin descripción de área no coinciden."
            ),
        ),
    ] = None,
) -> SmnAlertasResponse:
    if (lat is None) != (lon is None):
        raise HTTPException(
            status_code=422, detail="lat_and_lon_must_be_given_together"
        )
    logger.info(
        "GET /alertas-smn located=%s area_filter=%s", lat is not None, bool(area)
    )
    # Late: answer with what is in memory; `available=False` there means "unknown", never "no alerts". The
    # refresh keeps running and fills the memory for the next request.
    result = await within(
        "smn_alerts", get_smn_alertas(lat=lat, lon=lon),
        detail="smn_alerts_unavailable", fallback=lambda: peek_smn_alertas(lat=lat, lon=lon),
    )
    if not result.available:
        mark_missing(response, ["smn_alerts"])
    if area and area.strip():
        result = result.model_copy(
            update={"alertas": filtrar_por_area(result.alertas, area)}
        )
    return result
