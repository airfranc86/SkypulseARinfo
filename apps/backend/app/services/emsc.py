"""Cliente async para la API FDSN de EMSC (seismicportal.eu) — sismos en Argentina.

EMSC incluye datos de la red NSNA (Red Sismológica Nacional Argentina / INPRES),
lo que permite obtener eventos con menor latencia que USGS para el territorio argentino.
El formato text (pipe-delimited) se usa porque el formato geojson retorna HTTP 400.
"""
from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Final

from cachetools import TTLCache
from httpx import HTTPStatusError, TimeoutException as HttpxTimeout

from app.core import cache_status, usage_counter
from app.core.config import settings
from app.core.http_client import get_client
from app.core.refresco import horizonte_de_refresco, refrescando
from app.schemas.earthquakes import EarthquakeEvent, EarthquakesResponse
from app.services.smn import haversine

logger = logging.getLogger(__name__)

_CACHE_KEY: Final = "emsc_ar_recent"
_event_cache: TTLCache = TTLCache(maxsize=1, ttl=settings.cache_ttl_earthquakes_seconds)
_cache_lock = asyncio.Lock()
_fetched_at: dict[str, float] = {}


def _now() -> float:
    return time.monotonic()


def _current() -> list[list[str]] | None:
    """The cached copy, unless the warmup job is running and it expires before the job's next run."""
    cached = _event_cache.get(_CACHE_KEY)
    horizon = horizonte_de_refresco()
    if cached is None or horizon is None:
        return cached
    left = _fetched_at.get("en", 0.0) + settings.cache_ttl_earthquakes_seconds - _now()
    return cached if left >= horizon else None


async def _cached_rows() -> list[list[str]]:
    """The rows from the cache, or from EMSC. Raises when EMSC fails; the copy in the cache stays.

    With a current copy nobody waits for the lock: the warmup job holds it while it renews.
    """
    cached = _current()
    cache_status.record(cached is not None)
    if cached is not None:
        return cached
    async with _cache_lock:
        cached = _current()
        if cached is not None:
            return cached
        rows = await _fetch_emsc()
        _event_cache[_CACHE_KEY] = rows
        _fetched_at["en"] = _now()
        return rows


async def precargar() -> bool:
    """Renew the copy if it is about to expire. False when EMSC did not answer."""
    try:
        with refrescando(horizonte_de_refresco() or 90.0):
            await _cached_rows()
    except Exception as exc:  # noqa: BLE001
        logger.warning("EMSC warmup failed: %s", type(exc).__name__)
        return False
    return True

_EMSC_URL: Final = "https://www.seismicportal.eu/fdsnws/event/1/query"

_AR_BBOX = {
    "minlatitude": -55,
    "maxlatitude": -21,
    "minlongitude": -76,
    "maxlongitude": -53,
}


async def _fetch_emsc() -> list[list[str]]:
    """HTTP GET a EMSC FDSN en formato text. Retorna lista de filas parseadas.

    Formato de columnas (0-indexed):
    0=EventID, 1=Time, 2=Latitude, 3=Longitude, 4=Depth/km,
    5=Author, 6=Catalog, 7=Contributor, 8=ContribID,
    9=MagType, 10=Magnitude, 11=MagAuthor, 12=EventLocationName
    """
    starttime = (datetime.now(timezone.utc) - timedelta(days=30)).strftime("%Y-%m-%dT%H:%M:%S")
    params = {
        **_AR_BBOX,
        "format": "text",
        "minmagnitude": 2.0,
        "orderby": "time",
        "limit": 100,
        "starttime": starttime,
    }
    client = get_client()
    usage_counter.record("emsc")
    resp = await client.get(
        _EMSC_URL,
        params=params,
        timeout=settings.http_timeout_seconds,
    )
    resp.raise_for_status()

    rows: list[list[str]] = []
    for line in resp.text.strip().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split("|")]
        if len(parts) >= 13:
            rows.append(parts)
    return rows


def _parse_emsc_row(parts: list[str], user_lat: float, user_lon: float) -> EarthquakeEvent | None:
    """Convierte una fila EMSC text a EarthquakeEvent. None si el payload es inválido."""
    try:
        event_id = parts[0]
        time_str = parts[1]
        ev_lat = float(parts[2])
        ev_lon = float(parts[3])
        depth_km = float(parts[4])
        magnitude = float(parts[10])
        place = parts[12]

        # EMSC time puede ser: "2026-05-26T21:27:44.5", "2026-05-26T21:27:44" o "2026-05-26T21:27"
        time_clean = time_str.split(".")[0].strip()  # elimina fracción de segundos
        if len(time_clean) == 16:  # "YYYY-MM-DDTHH:MM"
            occurred_at = datetime.strptime(time_clean, "%Y-%m-%dT%H:%M").replace(tzinfo=timezone.utc)
        else:  # "YYYY-MM-DDTHH:MM:SS"
            occurred_at = datetime.strptime(time_clean, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)

        distance_km = haversine(user_lat, user_lon, ev_lat, ev_lon)
        event_url = f"https://www.seismicportal.eu/eventdetails.html?unid={event_id}"

        return EarthquakeEvent(
            id=f"emsc-{event_id}",
            place=place,
            magnitude=round(magnitude, 1),
            depth_km=round(abs(depth_km), 1),
            occurred_at=occurred_at,
            lat=round(ev_lat, 4),
            lon=round(ev_lon, 4),
            distance_km=round(distance_km, 1),
            usgs_url=event_url,
            source="emsc",
        )
    except (KeyError, TypeError, ValueError, IndexError) as exc:
        logger.warning("EMSC: error parseando fila [%s]: %s", parts[0] if parts else "?", exc)
        return None


async def get_recent_earthquakes(
    user_lat: float,
    user_lon: float,
    radius_km: float = 500.0,
) -> EarthquakesResponse:
    """
    Sismos recientes (≥ 2.0) en Argentina desde EMSC.
    Incluye datos de la red NSNA/INPRES con menor latencia que USGS.
    Ante error HTTP: retorna lista vacía (degradación controlada).
    """
    rows: list[list[str]] = []
    try:
        rows = await _cached_rows()
    except HttpxTimeout:
        logger.warning("EMSC request timeout")
    except HTTPStatusError as exc:
        logger.warning("EMSC HTTP error: %s", exc.response.status_code)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logger.warning("EMSC fetch failed: %s", exc)

    events: list[EarthquakeEvent] = []
    for row in rows:
        ev = _parse_emsc_row(row, user_lat, user_lon)
        if ev is None:
            continue
        if ev.distance_km > radius_km:
            continue
        # EMSC usa nombres en mayúsculas: "SAN JUAN, ARGENTINA"
        if "ARGENTINA" not in ev.place.upper():
            continue
        events.append(ev)

    events.sort(key=lambda e: e.occurred_at, reverse=True)
    return EarthquakesResponse(total=len(events), radius_km=radius_km, events=events)
