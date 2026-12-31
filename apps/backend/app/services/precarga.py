"""Precarga de cachés: deja pedido de antemano lo que la gente espera de las fuentes lentas.

Por cada punto de `settings.puntos_de_precarga` pide lo mismo que `/api/weather/dashboard` (ahora, diario de dos modelos,
horario best_match y ECMWF, METAR cercano) y después los volcanes, los avisos del SMN y los sismos.
La app hace además una corrida al arrancar (`main.py`): un deploy vacía la memoria. Todo pasa por las cachés de
siempre, con `refrescando(HORIZONTE_SEGUNDOS)`: solo sale a la red lo que vence antes de la próxima corrida, así que
correrla seguido no gasta de más. Va de a un punto por vez (cuida la CPU del plan gratis y los topes por minuto) y no
cancela pedidos en vuelo: pasado el plazo, lo que falta queda para la corrida siguiente.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from contextlib import nullcontext

from app.core.config import settings
from app.core.rate_limit_pause import openmeteo_pause
from app.core.refresco import horizonte_de_refresco, refrescando
from app.services import emsc, usgs
from app.services.metar_observation import get_nearest_metar_observation
from app.services.oavv import get_volcanes
from app.services.openmeteo import (
    DASHBOARD_HOURLY_DAYS,
    get_current,
    get_hourly_forecast_ecmwf,
    get_hourly_forecast_ext,
    get_multi_model_daily,
)
from app.services.smn_alertas import get_smn_alertas_en_corrida

logger = logging.getLogger(__name__)

# Lo que venza en menos de esto se renueva ya. Pensado para un schedule cada 5 minutos.
HORIZONTE_SEGUNDOS = 90.0
PLAZO_SEGUNDOS = 60.0
# Tras un 429, cuánto se deja la prueba de salida a las personas. Sin visitas la pausa no se cierra sola, así que
# pasado este plazo la precarga prueba ella: a lo sumo frena Open-Meteo 2 minutos de cada 15, no de cada 5.
ESPERA_TRAS_429_SEGUNDOS = 600.0

_en_curso = asyncio.Lock()


def reset_para_tests() -> None:
    global _en_curso
    _en_curso = asyncio.Lock()


async def _precargar_punto(lat: float, lon: float) -> bool:
    """True si las cuatro series de Open-Meteo quedaron con dato. El METAR es opcional (el dashboard tampoco lo exige)."""
    pedidos = (
        get_current(lat, lon),
        get_multi_model_daily(lat, lon, days=7),
        get_hourly_forecast_ext(lat, lon, days=DASHBOARD_HOURLY_DAYS),
        get_hourly_forecast_ecmwf(lat, lon, days=DASHBOARD_HOURLY_DAYS),
        get_nearest_metar_observation(lat, lon),
    )
    resultados = await asyncio.gather(*pedidos, return_exceptions=True)
    for resultado in resultados:
        if isinstance(resultado, Exception):
            logger.warning("precarga: un pedido falló (%s)", type(resultado).__name__)
    return all(r is not None and not isinstance(r, Exception) for r in resultados[:4])


async def _precargar_metar(lat: float, lon: float) -> None:
    """El METAR no depende de Open-Meteo: se precarga aunque el punto quede diferido."""
    try:
        await get_nearest_metar_observation(lat, lon)
    except Exception as exc:  # noqa: BLE001 - es opcional
        logger.warning("precarga: un pedido falló (%s)", type(exc).__name__)


async def _disponible(nombre: str, pedido) -> bool:
    try:
        return bool((await pedido()).available)
    except Exception as exc:  # noqa: BLE001 - un paso que falla no frena los otros
        logger.warning("precarga: %s falló (%s)", nombre, type(exc).__name__)
        return False


async def _precargar_sismos() -> bool:
    """Las dos fuentes de sismos: una sola copia de cada una sirve a todos (el radio se filtra después)."""
    return all(await asyncio.gather(emsc.precargar(), usgs.precargar()))


async def precargar(*, horizonte: float | None = HORIZONTE_SEGUNDOS) -> dict[str, str | int]:
    """Una corrida. Devuelve solo el estado y contadores: nunca coordenadas.

    `horizonte=None` es la corrida de arranque: no fuerza pedidos, así lo que tiene copia guardada en Upstash entra a
    memoria al instante y se refresca por detrás, y nadie queda esperando a la precarga.
    """
    if _en_curso.locked():
        return {"estado": "en_curso"}
    async with _en_curso:
        inicio = time.monotonic()
        puntos = settings.puntos_de_precarga
        cuentas = {"puntos": 0, "puntos_con_fallas": 0, "puntos_diferidos": 0, "volcanes": 0, "avisos_smn": 0, "sismos": 0}
        with nullcontext() if horizonte is None else refrescando(horizonte):
            for i, (lat, lon) in enumerate(puntos):
                if time.monotonic() - inicio >= PLAZO_SEGUNDOS:
                    cuentas["puntos_diferidos"] += len(puntos) - i
                    break
                # Con un 429 reciente no se insiste en Open-Meteo: la prueba de salida es para una persona.
                if openmeteo_pause.open_or_recently_expired(ESPERA_TRAS_429_SEGUNDOS):
                    cuentas["puntos_diferidos"] += 1
                    await _precargar_metar(lat, lon)
                    continue
                cuentas["puntos"] += 1
                if not await _precargar_punto(lat, lon):
                    cuentas["puntos_con_fallas"] += 1
            if time.monotonic() - inicio < PLAZO_SEGUNDOS:
                cuentas["volcanes"] = int(await _disponible("volcanes", get_volcanes))
            if time.monotonic() - inicio < PLAZO_SEGUNDOS:
                cuentas["avisos_smn"] = int(await _disponible("avisos del SMN", get_smn_alertas_en_corrida))
            if time.monotonic() - inicio < PLAZO_SEGUNDOS:
                cuentas["sismos"] = int(await _precargar_sismos())
        completa = cuentas["volcanes"] and cuentas["avisos_smn"] and cuentas["sismos"] and not (
            cuentas["puntos_con_fallas"] or cuentas["puntos_diferidos"]
        )
        resumen: dict[str, str | int] = {
            "estado": "completa" if completa else "incompleta",
            **cuentas,
            "duracion_ms": int((time.monotonic() - inicio) * 1000),
        }
        logger.info("precarga %s", json.dumps(resumen))
        return resumen
