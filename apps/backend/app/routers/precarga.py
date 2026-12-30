"""POST /api/precarga/ejecutar -> 200 {estado, ...contadores} | 401 (lo llama QStash cada 5 minutos, firmado).

Misma verificación de firma que `/api/alertas/evaluar`, con su propia URL (`PRECARGA_URL`): una firma para otro destino no
vale acá. Con `PRECARGA_ACTIVA` apagada responde 200 `{"estado": "apagada"}` sin pedir nada (200 para que QStash no
reintente). El cuerpo se firma pero no se interpreta.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, HTTPException, Request

from app.core.client_context import PRECARGA_JOB_CLIENT_KEY, con_clave_de_cliente
from app.core.config import settings
from app.core.rate_limit import limiter
from app.routers.alertas import motivo_de_rechazo_del_pedido
from app.services import precarga

logger = logging.getLogger(__name__)

router = APIRouter()


@router.post("/ejecutar", include_in_schema=False)
@limiter.limit("10/minute")
async def post_ejecutar(request: Request) -> dict[str, str | int]:
    motivo, _ = await motivo_de_rechazo_del_pedido(request, settings.precarga_url)
    if motivo is not None:
        logger.warning("precarga: pedido rechazado sin firma válida motivo=%s", motivo)
        raise HTTPException(status_code=401, detail="no_autorizado")
    if not settings.precarga_activa:
        return {"estado": "apagada"}
    with con_clave_de_cliente(PRECARGA_JOB_CLIENT_KEY):
        return await precarga.precargar()
