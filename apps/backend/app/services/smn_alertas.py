"""
Client for the SMN (Servicio Meteorologico Nacional) official CAP alert feed.

Source: the SMN open-data CAP feed, licence CC BY 4.0 (Copyright SMN).
  - RSS index: ``settings.smn_cap_feed_url`` (``https://ssl.smn.gob.ar/CAP/AR.php``).
    One ``<item>`` per alert; ``<guid>`` is the URL of that alert's CAP XML.
  - One CAP 1.2 XML document per alert. Its ``areaDesc`` is usually empty (it is
    returned as ``area`` when present, with any ``geocode``): the reliable location data is the ``polygon`` (``"lat,lon lat,lon ..."``), so we filter by
    point-in-polygon.

The SMN website itself uses ``ws1.smn.gob.ar/v1/warning/alert/area``, which needs a
session JWT. It is NOT an open API and must not be used. The old unofficial
``ws.smn.gob.ar/alerts/type/{AL,AC}`` endpoint answers 404 and was removed (FRA-361).

Design:
  - Incremental cache keyed by ``guid``: a refresh re-reads the RSS (cheap, ~60 KB) and
    downloads only the CAP documents it has not seen. Entries whose guid left the RSS are
    dropped. Expired alerts stay cached while they are still listed (so they are not
    downloaded again on every refresh) and are filtered out of every response.
  - ``available=False`` means "we do not know", never "no alerts". It is returned when the
    RSS cannot be read and the cached copy is older than ``smn_cap_stale_max_seconds``,
    or when any CAP document of the last read could not be resolved yet: a transient
    failure (network, timeout, 429, HTTP status other than 200, time budget) or a content
    failure still below the quarantine threshold (the guids are retried on the next
    refresh; the successful ones stay cached). In that case the alert list is empty. The
    public function never raises.
  - A new batch is about 300 new documents, more than the SMN lets through at once. So
    while a read is only cut short (transient failures, no unusable document and no feed
    item skipped), the last complete one keeps being served, together with whatever arrived
    since, for up to ``smn_cap_stale_max_seconds`` counted from that complete read.
  - Quarantine: a document that downloads with HTTP 200 but is unusable (malformed XML, no
    polygon, unreadable date, missing status, DTD, over the byte cap) fails by content.
    After ``smn_cap_content_failures_before_skip`` consecutive content failures (default 3;
    the file may be half written at first) its guid is quarantined: it is never in a
    response, it is not downloaded again while it stays listed in the RSS, and it counts
    as resolved, so one permanently broken document does not blank the feature. A guid
    that leaves the RSS is forgotten (when it comes back it is a new alert); a successful
    parse resets its counter. Transient failures never count towards quarantine.
  - The CAP parser uses the stdlib ``xml.etree.ElementTree`` (no new dependency). Hardening:
    a streamed byte cap per document, DTDs and non-UTF-8 (NUL-bearing) content are
    rejected before parsing, only same-origin guid URLs and the SMN heat wave documents
    (https) are fetched (no SSRF through a tampered feed) and the number of RSS items is bounded.
  - The index URL sometimes answers an HTML page instead of the RSS, and the next request can
    get the RSS (seen on 2026-12-03; a unique query string does not get around it). So an
    index that downloads but is rejected is asked again after a short pause, up to
    `_FEED_ATTEMPTS` requests per refresh; each rejection logs the HTTP status, the content
    type and encoding, the Cloudflare cache status, the size and the first bytes. An index
    that answers 502, 503 or 504 is asked again after a longer pause, up to
    `_FEED_SERVER_ERROR_ATTEMPTS` requests per refresh. Any other feed that never arrived
    (network, another HTTP status, 429, byte cap) is not asked again. CAP document bodies
    are never logged.
  - A refresh holds the single-flight lock, so downloading the CAP documents has a time
    budget; whatever finished is kept and the rest is retried on the next refresh.
  - The SMN answers 429 beyond "200 requests every 10 minutes for XML feeds" (seen on
    2026-10-06). A cold read costs 1 + one request per alert (~93). After a 429 the rest
    of that refresh is not sent and the next attempt waits the whole window; any other
    failure backs off 1, 2, 4, 8 and then 10 minutes between attempts.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import time
import unicodedata
import xml.etree.ElementTree as ET
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from types import MappingProxyType
from typing import Final
from urllib.parse import unquote, urljoin, urlsplit

from httpx import HTTPStatusError, Response, TimeoutException
from pydantic import ValidationError

from app.core import cache_status, usage_counter
from app.core.config import settings
from app.core.http_client import get_client
from app.core.refresco import horizonte_de_refresco
from app.core.upstash import get_redis
from app.schemas.smn_alertas import SmnAlerta, SmnAlertasResponse, SmnArea, SmnGeocode

logger = logging.getLogger(__name__)

_CAP_NS: Final = "{urn:oasis:names:tc:emergency:cap:1.2}"

# Caps on the area text kept per alert, so the in-memory cache stays small (512 MB host).
_MAX_AREA_DESC: Final = 500
_MAX_GEOCODES: Final = 50
_MAX_FIELD: Final = 100

# NOT a browser User-Agent: the SMN sniffs it and answers `/CAP/AR.php` with an HTML page
# (text/html, "<!DOCTYPE html>") to browsers and with the RSS to everything else
# (checked on 2026-10-06 with a Chrome UA, curl, the httpx default and this one).
_HEADERS: Final = {
    "User-Agent": f"SkyPulse/1.0 (+{settings.public_site_url})",
    "Accept": "application/rss+xml, application/xml;q=0.9, text/xml;q=0.8",
}

# Requests for one read of the index while what arrives is not the feed, and the pause between.
_FEED_ATTEMPTS: Final = 3
_FEED_RETRY_PAUSE_SECONDS: Final = 1.0
# The index answered 502, 503 or 504 (the SMN's server or its CDN, not us): seen on 2026-12-14
# and 2026-12-15, each time a whole alert run lost. It is asked again within the same read,
# up to this many requests in all, with a longer pause than for a rejected body.
_FEED_SERVER_ERROR_STATUSES: Final = frozenset({502, 503, 504})
_FEED_SERVER_ERROR_ATTEMPTS: Final = 3
_FEED_SERVER_ERROR_PAUSE_SECONDS: Final = 5.0
# How much of a rejected feed index is logged.
_REJECTED_PREVIEW_BYTES: Final = 100
# Links logged from a rejected index. Both repetitions are bounded, so a large body
# without matches stays linear.
_REJECTED_LINKS_LOGGED: Final = 10
_REJECTED_LINK: Final = re.compile(
    rb"""href\s{0,4}=\s{0,4}["']([^"'<>]{1,200})|(https?://[^\s"'<>]{1,200})"""
)
# What the HTML variant of the index says while there is nothing to warn about.
_NO_ALERTS_MARKERS: Final = (
    b"<title>RSS CAP SMN</title>",
    b"No se han emitido Avisos Meteorologicos en la REPUBLICA ARGENTINA",
)
# Where the CAP documents live; the HTML page also links styles and itself.
_DOCUMENTS_PATH_PREFIX: Final = "/feeds/CAP/"
# The only origin followed besides the feed's own: where the heat wave documents live.
_HEAT_HOST: Final = "www3.smn.gob.ar"
_HEAT_PATH_PREFIX: Final = "/feeds/CAP/"
# Also lists heat wave documents (2026-12-12), but its https answered 522; the feed origin
# serves the same paths, so they are read from there.
_FORMS_HOST: Final = "forms.smn.gob.ar"

# Cap on the RSS body (62 KB / 92 items on 2026-10-06; ~30x headroom).
_FEED_MAX_BYTES: Final = 2 * 1024 * 1024
# Cap on the RSS items we follow; more than this is treated as an incomplete read.
_MAX_FEED_ITEMS: Final = 1000  # 332 listed on 2026-12-12, during storms
# Parsed documents survive Render's cold starts in one Upstash hash (field = document URL, value =
# its XML, read back through `parse_cap_alert`). One read per refresh, and writes only when the SMN
# published something new. Without Upstash, or with it down, documents are downloaded as before.
_STORED_DOCUMENTS_KEY: Final = "skypulse:smn_cap_documents:v1"
_STORED_DOCUMENTS_TTL_SECONDS: Final = 48 * 3600
# Passes over the documents a refresh may make. The SMN publishes about 300 documents per batch and one
# pass of `_DOCUMENTS_BUDGET_SECONDS` reaches about 175 from Render; the alert run is allowed to make
# more, a web request makes one (it must answer soon).
_RUN_PASSES: Final = 3
# Simultaneous CAP document downloads during a refresh.
_MAX_CONCURRENT_DOCUMENTS: Final = 8
# Time budget for the CAP document downloads of one refresh (a normal cold read takes ~1 s).
_DOCUMENTS_BUDGET_SECONDS: Final = 20.0
# While the last refresh was not clean (feed down or documents failed) retry sooner than the
# regular TTL: after 60 s the first time, doubling up to 10 minutes.
_RETRY_BASE_SECONDS: Final = 60.0
_RETRY_MAX_SECONDS: Final = 600.0
# After an HTTP 429 wait out the SMN's whole 10-minute window.
_RATE_LIMIT_BACKOFF_SECONDS: Final = 600.0
# Logged on a 429: what the answer says about the limit and whether the CDN or the SMN sent it.
_RATE_LIMIT_HEADERS: Final = (
    "retry-after",
    "x-ratelimit-limit",
    "x-ratelimit-remaining",
    "x-ratelimit-reset",
    "cf-cache-status",
    "server",
)

# CAP severity -> `nivel` (the colour the frontend draws), in ONE place.
#   Severe   -> naranja : verified by the owner on 2026-10-06.
#   Moderate -> amarillo: ASSUMPTION, not yet verified (the feed carries no colour).
#   Extreme  -> rojo    : ASSUMPTION, not yet verified (no Extreme alert seen yet).
# Anything else (Minor, Unknown, missing, ...) -> "otro".
NIVEL_OTRO: Final = "otro"
SEVERITY_TO_NIVEL: Final[Mapping[str, str]] = MappingProxyType(
    {"extreme": "rojo", "severe": "naranja", "moderate": "amarillo"}
)

# Tolerance for "the point lies on a polygon edge" (degrees; squared degrees for the
# cross product). Far below the 0.02 degree grid of the SMN polygons.
_EDGE_TOLERANCE: Final = 1e-9

Polygon = tuple[tuple[float, float], ...]  # (lat, lon) vertices, closing vertex removed


class CapParseError(ValueError):
    """A CAP document (or the RSS index) cannot be used."""


class RateLimitedError(Exception):
    """The SMN answered HTTP 429 (Too Many Requests)."""


class UnexpectedStatusError(Exception):
    """A 2xx other than 200 (for example 204): no document to read, a transient failure."""


@dataclass(frozen=True, slots=True)
class CapAlert:
    """A parsed CAP alert: what we return plus what we need to filter it."""

    alerta: SmnAlerta
    status: str
    polygons: tuple[Polygon, ...]


@dataclass(frozen=True, slots=True)
class FeedItems:
    guids: tuple[str, ...]
    skipped: int  # items we could not follow (no URL, foreign host, over the cap)


@dataclass(frozen=True, slots=True)
class _FeedState:
    entries: Mapping[str, CapAlert] = field(default_factory=dict)
    next_attempt_at: float | None = None  # monotonic seconds; None = never tried
    last_feed_ok: float | None = None  # monotonic seconds of the last good RSS read
    complete: bool = False  # every item of the last good RSS read is in `entries`
    failures: int = 0  # consecutive refreshes that were not clean
    # guid -> consecutive content failures (downloaded with HTTP 200 but unusable); a count
    # at or above the threshold means the guid is quarantined.
    content_failures: Mapping[str, int] = field(default_factory=dict)
    # The last complete read, kept only while the current one is cut short.
    previous_complete: Mapping[str, CapAlert] = field(default_factory=dict)
    previous_complete_at: float | None = None  # monotonic seconds


# Antigüedad máxima de la última lectura para responder con ella mientras se refresca en segundo plano.
# VALOR SUPUESTO: el TTL de 30 min más 15. Más vieja que esto, el pedido espera al SMN como antes.
# Los avisos vencidos (`fecha_hasta`) se descartan en cada respuesta, también con la copia.
_SWR_MAX_AGE_SECONDS: Final = 2700.0

_state: _FeedState = _FeedState()
_cache_lock = asyncio.Lock()
_refresh_task: asyncio.Task | None = None


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _monotonic() -> float:
    return time.monotonic()


def reset_cache() -> None:
    """Forget everything read so far (used by tests; also drops the lock, which binds to a loop)."""
    global _state, _cache_lock, _refresh_task
    _refresh_task = None
    _state = _FeedState()
    _cache_lock = asyncio.Lock()


# ---------------------------------------------------------------------------
# Pure helpers: severity, geometry, parsing
# ---------------------------------------------------------------------------


def severity_to_nivel(severity: str | None) -> str:
    if severity is None:
        return NIVEL_OTRO
    return SEVERITY_TO_NIVEL.get(severity.strip().lower(), NIVEL_OTRO)


def _on_segment(
    lat: float, lon: float, lat_a: float, lon_a: float, lat_b: float, lon_b: float
) -> bool:
    cross = (lon - lon_a) * (lat_b - lat_a) - (lat - lat_a) * (lon_b - lon_a)
    if abs(cross) > _EDGE_TOLERANCE:
        return False
    return (
        min(lat_a, lat_b) - _EDGE_TOLERANCE
        <= lat
        <= max(lat_a, lat_b) + _EDGE_TOLERANCE
        and min(lon_a, lon_b) - _EDGE_TOLERANCE
        <= lon
        <= max(lon_a, lon_b) + _EDGE_TOLERANCE
    )


def point_in_polygon(lat: float, lon: float, polygon: Polygon) -> bool:
    """Ray casting over (lat, lon) vertices, treated as planar coordinates.

    Fine for the small, mid-latitude polygons of the SMN (no antimeridian). A point on an
    edge or on a vertex counts as inside. The closing vertex is optional.
    """
    count = len(polygon)
    if count < 3:
        return False
    inside = False
    previous = count - 1
    for current in range(count):
        lat_i, lon_i = polygon[current]
        lat_j, lon_j = polygon[previous]
        if _on_segment(lat, lon, lat_i, lon_i, lat_j, lon_j):
            return True
        if (lon_i > lon) != (lon_j > lon):
            lat_cross = lat_i + (lon - lon_i) * (lat_j - lat_i) / (lon_j - lon_i)
            if lat < lat_cross:
                inside = not inside
        previous = current
    return inside


def _reject_unsafe_xml(xml: bytes) -> None:
    """Real SMN XML is plain UTF-8 without a DTD: refuse anything else before parsing.

    The stdlib parser expands entities and decodes UTF-16/32 (which would hide a DOCTYPE
    from a byte search); a NUL byte is never valid in UTF-8 XML.
    """
    if b"\x00" in xml or b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
        raise CapParseError("DTD or non-UTF-8 content is not accepted")


def _text(element: ET.Element, tag: str) -> str | None:
    value = element.findtext(f"{_CAP_NS}{tag}")
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


def _parse_datetime(value: str | None, name: str) -> datetime | None:
    if value is None:
        return None
    try:
        parsed = datetime.fromisoformat(
            value[:-1] + "+00:00" if value.endswith("Z") else value
        )
    except ValueError as exc:
        raise CapParseError(f"invalid {name}") from exc
    if parsed.tzinfo is None:
        raise CapParseError(f"{name} has no timezone")
    return parsed


def _parse_polygon(text: str) -> Polygon:
    points: list[tuple[float, float]] = []
    for token in text.split():
        try:
            lat_text, lon_text = token.split(",")
            lat, lon = float(lat_text), float(lon_text)
        except ValueError as exc:
            raise CapParseError("invalid polygon vertex") from exc
        if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
            raise CapParseError("polygon vertex out of range")
        points.append((lat, lon))
    if len(points) > 1 and points[0] == points[-1]:
        points.pop()
    if len(points) < 3:
        raise CapParseError("polygon needs at least 3 vertices")
    return tuple(points)


def _parse_area(info: ET.Element) -> SmnArea | None:
    """Description and geocodes of every `<area>`; None if the feed gives neither."""
    descriptions: list[str] = []
    codes: list[SmnGeocode] = []
    for area in info.iterfind(f"{_CAP_NS}area"):
        description = _text(area, "areaDesc")
        if description and description not in descriptions:
            descriptions.append(description)
        for geocode in area.iterfind(f"{_CAP_NS}geocode"):
            name, value = _text(geocode, "valueName"), _text(geocode, "value")
            if name is None or value is None:
                logger.debug("SMN CAP: geocode without valueName/value ignored")
                continue
            if len(codes) < _MAX_GEOCODES:
                codes.append(SmnGeocode(nombre=name[:_MAX_FIELD], valor=value[:_MAX_FIELD]))
    if not descriptions and not codes:
        return None
    joined = "; ".join(descriptions)[:_MAX_AREA_DESC] or None
    return SmnArea(descripcion=joined, codigos=codes)


def filtrar_por_area(alertas: list[SmnAlerta], area: str | None) -> list[SmnAlerta]:
    """Keep the alerts whose area description contains `area` (case/accent-insensitive).

    A blank `area` keeps everything. Alerts without an area description never match: the
    SMN often leaves it empty, so for those use the lat/lon filter instead.
    """
    needle = _normalizar_tipo(area) if area else ""
    if not needle:
        return alertas
    return [
        a
        for a in alertas
        if a.area is not None
        and a.area.descripcion is not None
        and needle in _normalizar_tipo(a.area.descripcion)
    ]


def _pick_info(root: ET.Element) -> ET.Element:
    infos = root.findall(f"{_CAP_NS}info")
    if not infos:
        raise CapParseError("no <info> block")
    for info in infos:
        if (_text(info, "language") or "").lower().startswith("es"):
            return info
    return infos[0]


def parse_cap_alert(xml: bytes) -> CapAlert:
    """Parse one CAP 1.2 document. Raises `CapParseError` if it is unusable."""
    _reject_unsafe_xml(xml)
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as exc:
        raise CapParseError(f"malformed XML: {exc}") from exc
    if root.tag != f"{_CAP_NS}alert":
        raise CapParseError("root element is not a CAP 1.2 <alert>")

    status = _text(root, "status")
    if status is None:
        raise CapParseError("missing <status>")
    info = _pick_info(root)
    event = _text(info, "event")
    if event is None:
        raise CapParseError("missing <event>")

    polygons = tuple(
        _parse_polygon(polygon.text or "")
        for polygon in info.iterfind(f"{_CAP_NS}area/{_CAP_NS}polygon")
    )
    if not polygons:
        raise CapParseError("no <polygon>")

    severity = _text(info, "severity")
    onset = _parse_datetime(_text(info, "onset"), "onset")
    expires = _parse_datetime(_text(info, "expires"), "expires")
    try:
        alerta = SmnAlerta(
            nivel=severity_to_nivel(severity),
            tipo=event,
            fecha_desde=onset,
            fecha_hasta=expires,
            descripcion=_text(info, "description") or _text(info, "headline") or event,
            severidad=severity,
            instruccion=_text(info, "instruction"),
            area=_parse_area(info),
        )
    except ValidationError as exc:
        raise CapParseError(
            f"unusable alert fields: {exc.error_count()} errors"
        ) from exc
    return CapAlert(alerta=alerta, status=status, polygons=polygons)


def _document_url(url: str, feed_url: str) -> str | None:
    """The URL to download for an RSS item, or None if the item must not be followed.

    Followed: documents on the feed's own origin, and the heat wave documents, which the
    feed lists on `_HEAT_HOST` as plain http (seen on 2026-12-03); those go out as https.
    """
    candidate, base = urlsplit(url), urlsplit(feed_url)
    if (candidate.scheme, candidate.netloc) == (base.scheme, base.netloc):
        return url
    if (
        candidate.scheme in ("http", "https")
        and candidate.netloc == _FORMS_HOST
        and candidate.path.startswith(_HEAT_PATH_PREFIX)
        and ".." not in unquote(candidate.path)
    ):
        return candidate._replace(scheme=base.scheme, netloc=base.netloc).geturl()
    if (
        candidate.scheme in ("http", "https")
        and candidate.netloc == _HEAT_HOST
        and candidate.path.startswith(_HEAT_PATH_PREFIX)
        and ".." not in unquote(candidate.path)
    ):
        return candidate._replace(scheme="https").geturl()
    return None


def parse_feed_items(xml: bytes, feed_url: str) -> FeedItems:
    """Read the RSS index: the CAP document URLs, deduplicated, in feed order."""
    _reject_unsafe_xml(xml)
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as exc:
        raise CapParseError(f"malformed feed XML: {exc}") from exc
    channel = root.find("channel")
    if root.tag != "rss" or channel is None:
        raise CapParseError("the feed is not an RSS channel")

    guids: dict[str, None] = {}
    skipped = 0
    for item in channel.iterfind("item"):
        raw = (item.findtext("guid") or item.findtext("link") or "").strip()
        url = _document_url(raw, feed_url) if raw else None
        if url is None:
            skipped += 1
            continue
        if url not in guids and len(guids) >= _MAX_FEED_ITEMS:
            skipped += 1
            continue
        guids[url] = None
    return FeedItems(guids=tuple(guids), skipped=skipped)


# ---------------------------------------------------------------------------
# Push notifications: deduplication key and filter (FRA-359)
# ---------------------------------------------------------------------------

# Alert type we push, and the levels that qualify (yellow or above; "otro" does not).
_TIPO_NOTIFICABLE: Final = "tormentas"
_NIVELES_NOTIFICABLES: Final = frozenset({"amarillo", "naranja", "rojo"})

# (zone slug, type, level, start date): see `clave_dedupe`.
ClaveDedupe = tuple[str, str, str, datetime | None]


def clave_dedupe(zona_id: str, alerta: SmnAlerta) -> ClaveDedupe:
    """Key that identifies one alert for one zone, to never push it twice.

    The feed carries no stable identifier (the parser reads neither ``<identifier>`` nor
    ``<references>``), so the key is (zone, type, level, start date). It does not depend
    on the text: if the SMN rewrites the description of the same alert the key stays the
    same and nothing is re-sent, but a rise from yellow to orange changes ``nivel`` and
    yields a new key. Hashable, so it can go into a set or be part of a storage key.
    """
    return (zona_id, alerta.tipo, alerta.nivel, alerta.fecha_desde)


def _normalizar_tipo(tipo: str) -> str:
    """Case, accent and surrounding-space insensitive form of an alert type."""
    decomposed = unicodedata.normalize("NFKD", tipo.strip().casefold())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def es_aviso_de_tormenta_notificable(
    alerta: SmnAlerta, ahora: datetime | None = None
) -> bool:
    """True if the alert is a storm alert, yellow or above, and not expired.

    Other types (wind, rain, snow, ...) and level "otro" are never pushed. An expired
    alert (``fecha_hasta`` before ``ahora``) is not pushed; one that starts later is,
    as soon as it is published. ``ahora`` defaults to the module clock.
    """
    if _normalizar_tipo(alerta.tipo) != _TIPO_NOTIFICABLE:
        return False
    if alerta.nivel not in _NIVELES_NOTIFICABLES:
        return False
    now = _utcnow() if ahora is None else ahora
    return alerta.fecha_hasta is None or alerta.fecha_hasta >= now


# ---------------------------------------------------------------------------
# Network
# ---------------------------------------------------------------------------


def _short(url: str) -> str:
    return url.rsplit("/", 1)[-1][:120]


def _describe(response: Response) -> str:
    """Status and the headers that tell a CDN or error page apart from the real document."""
    headers = " ".join(
        f"{name}={response.headers.get(name, '-')[:80]!r}"
        for name in ("content-type", "content-encoding", "cf-cache-status")
    )
    return f"HTTP {response.status_code} {headers}"


async def _get_bytes(url: str, max_bytes: int) -> tuple[bytes, str]:
    """GET `url`, reading at most `max_bytes` (raises `CapParseError` if it is larger).

    Returns the body and a description of the response, for the log if it is rejected.
    """
    client = get_client()
    usage_counter.record("smn_alertas")
    async with client.stream(
        "GET", url, headers=_HEADERS, timeout=settings.http_timeout_seconds
    ) as response:
        if response.status_code == 429:
            headers = " ".join(
                f"{name}={response.headers.get(name, '-')[:80]!r}" for name in _RATE_LIMIT_HEADERS
            )
            raise RateLimitedError(f"the SMN answered 429 Too Many Requests: {headers}")
        response.raise_for_status()
        if response.status_code != 200:
            raise UnexpectedStatusError(f"HTTP {response.status_code}")
        declared = response.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > max_bytes:
            raise CapParseError(f"response larger than {max_bytes} bytes")
        chunks: list[bytes] = []
        total = 0
        async for chunk in response.aiter_bytes():
            total += len(chunk)
            if total > max_bytes:
                raise CapParseError(f"response larger than {max_bytes} bytes")
            chunks.append(chunk)
        description = _describe(response)
    return b"".join(chunks), description


@dataclass(frozen=True, slots=True)
class _Downloads:
    fetched: Mapping[str, CapAlert]
    # guid -> reason: downloaded with HTTP 200 but unusable. Any other failure (network,
    # timeout, 429, HTTP status, time budget) is transient and appears in neither mapping.
    content_failures: Mapping[str, str]
    rate_limited: bool
    raw: Mapping[str, bytes] = field(default_factory=dict)  # the XML of each fetched document


async def _fetch_documents(guids: list[str]) -> _Downloads:
    """Download and parse the given CAP documents.

    Documents that failed are left out of `fetched`; see `_Downloads` for the two classes
    of failure. After a 429 the documents not requested yet are skipped: they would be
    refused too and every request counts against the SMN window. Starts no download after
    `_DOCUMENTS_BUDGET_SECONDS`: the ones left count as transient.

    A download in flight is never cancelled: a cancelled request can stay stuck in the shared
    httpx pool, and on 2026-12-23 that left the whole API without outgoing connections. It ends
    by its own `http_timeout_seconds` (which limits each network step, not the whole download), so a
    pass may run somewhat over the budget.
    """
    semaphore = asyncio.Semaphore(_MAX_CONCURRENT_DOCUMENTS)
    fetched: dict[str, CapAlert] = {}
    content_failures: dict[str, str] = {}
    raw: dict[str, bytes] = {}
    rate_limited = False
    clock = asyncio.get_running_loop().time
    deadline = clock() + _DOCUMENTS_BUDGET_SECONDS
    out_of_time = False

    async def one(guid: str) -> None:
        nonlocal rate_limited, out_of_time
        async with semaphore:
            if rate_limited:
                return
            if clock() >= deadline:
                out_of_time = True
                return
            try:
                data, _ = await _get_bytes(guid, settings.smn_cap_document_max_bytes)
                fetched[guid] = parse_cap_alert(data)
                raw[guid] = data
            except RateLimitedError as exc:
                if not rate_limited:  # the others in flight got the same answer
                    logger.warning("smn_alertas: %s (after %d documents)", exc, len(fetched))
                rate_limited = True
            except CapParseError as exc:  # size cap, DTD/NUL, malformed or unusable CAP
                content_failures[guid] = f"{type(exc).__name__}: {str(exc)[:200]}"
            except Exception as exc:  # network, timeout, HTTP status
                logger.warning(
                    "smn_alertas: CAP document %s failed: %s: %s",
                    _short(guid),
                    type(exc).__name__,
                    str(exc)[:200],
                )

    await asyncio.gather(*(one(guid) for guid in guids))
    if out_of_time:
        logger.warning(
            "smn_alertas: document downloads over budget (%d of %d finished)",
            len(fetched) + len(content_failures),
            len(guids),
        )
    return _Downloads(dict(fetched), dict(content_failures), rate_limited, dict(raw))


async def _restore_documents(guids: list[str]) -> dict[str, CapAlert]:
    """The listed documents kept in Upstash by an earlier run. Any failure means "none"."""
    redis = get_redis()
    if redis is None or not guids:
        return {}
    try:
        values = await redis.hmget(_STORED_DOCUMENTS_KEY, *guids)
    except Exception as exc:  # noqa: BLE001 - Upstash down or odd answer: download as before
        logger.warning("smn_alertas: stored documents unavailable: %s", type(exc).__name__)
        return {}
    restored: dict[str, CapAlert] = {}
    for guid, text in zip(guids, values):
        if not isinstance(text, str):
            continue
        try:
            restored[guid] = parse_cap_alert(text.encode("utf-8"))
        except (CapParseError, UnicodeError):
            continue  # downloaded again, and the stored copy is replaced
    if restored:
        logger.info("smn_alertas: %d documents restored from Upstash", len(restored))
    return restored


async def _store_documents(listed: tuple[str, ...], new: Mapping[str, bytes]) -> None:
    """Keep the documents just downloaded and drop the ones no longer listed. Never raises."""
    redis = get_redis()
    if redis is None or not new:
        return
    mapping: dict[str, str] = {}
    for guid, data in new.items():
        try:
            mapping[guid] = data.decode("utf-8")
        except UnicodeDecodeError:
            continue
    listed_now = set(listed)
    try:
        if mapping:
            await redis.hset(_STORED_DOCUMENTS_KEY, mapping)
        stale = [g for g in await redis.hkeys(_STORED_DOCUMENTS_KEY) if g not in listed_now]
        if stale:
            await redis.hdel(_STORED_DOCUMENTS_KEY, *stale)
        await redis.expire(_STORED_DOCUMENTS_KEY, _STORED_DOCUMENTS_TTL_SECONDS)
    except Exception as exc:  # noqa: BLE001 - the next cold start downloads them again
        logger.warning("smn_alertas: documents not stored: %s", type(exc).__name__)


async def _download_documents(guids: list[str], passes: int) -> _Downloads:
    """`_fetch_documents`, then again for what is still missing, up to `passes` passes in all.

    Stops early when everything arrived or the SMN answered 429 (more requests would be refused too).
    """
    fetched: dict[str, CapAlert] = {}
    content_failures: dict[str, str] = {}
    raw: dict[str, bytes] = {}
    rate_limited = False
    pending = list(guids)
    for _ in range(max(1, passes)):
        part = await _fetch_documents(pending)
        fetched.update(part.fetched)
        content_failures.update(part.content_failures)
        raw.update(part.raw)
        rate_limited = rate_limited or part.rate_limited
        pending = [g for g in pending if g not in fetched and g not in content_failures]
        if not pending or rate_limited:
            break
    return _Downloads(fetched, content_failures, rate_limited, raw)


def _retry_delay(failures: int, rate_limited: bool) -> float:
    """Seconds to wait after `failures` consecutive refreshes that were not clean."""
    if rate_limited:
        return _RATE_LIMIT_BACKOFF_SECONDS
    exponent = min(max(failures - 1, 0), 10)
    return min(_RETRY_BASE_SECONDS * 2**exponent, _RETRY_MAX_SECONDS)


def _log_rejected_links(body: bytes) -> None:
    """Log the links of a rejected index, XML ones first.

    The SMN's HTML page may list the same documents as the feed; this shows whether it does.
    """
    links = dict.fromkeys(
        (href or url).decode("utf-8", "replace")
        for href, url in _REJECTED_LINK.findall(body)
    )
    logger.warning(
        "smn_alertas: rejected feed links: %d found, first %r",
        len(links),
        sorted(links, key=lambda link: ".xml" not in link)[:_REJECTED_LINKS_LOGGED],
    )


def _is_no_alerts_page(body: bytes) -> bool:
    """True for the SMN's HTML "no alerts" page. Any link means it may be listing something.

    The SMN serves HTML to browsers and its CDN caches whichever variant was asked first,
    so this page reaches us too.
    """
    return all(
        marker in body for marker in _NO_ALERTS_MARKERS
    ) and not _REJECTED_LINK.search(body)


def _html_feed_items(body: bytes, feed_url: str) -> FeedItems | None:
    """The CAP documents linked by the SMN's HTML page, or None if this is not that page or it links none.

    While there are alerts, the HTML variant of the index (see `_is_no_alerts_page`) lists the
    same documents as the RSS (331 links on 2026-12-11). Only documents under
    `_DOCUMENTS_PATH_PREFIX` that `_document_url` would follow are kept.
    """
    if _NO_ALERTS_MARKERS[0] not in body:
        return None
    guids: dict[str, None] = {}
    skipped = 0
    for href, bare in _REJECTED_LINK.findall(body):
        url = _document_url(urljoin(feed_url, (href or bare).decode("utf-8", "replace")), feed_url)
        path = unquote(urlsplit(url).path) if url else ""
        if not (path.startswith(_DOCUMENTS_PATH_PREFIX) and path.endswith(".xml") and ".." not in path):
            continue
        if url in guids:
            continue
        if len(guids) >= _MAX_FEED_ITEMS:
            skipped += 1
            continue
        guids[url] = None
    return FeedItems(guids=tuple(guids), skipped=skipped) if guids else None


async def _read_feed(feed_url: str) -> FeedItems:
    """Read the RSS index, asking again while what downloads is not the feed.

    A rejected body is asked again up to `_FEED_ATTEMPTS` requests, a timeout once more and a
    502/503/504 up to `_FEED_SERVER_ERROR_ATTEMPTS` requests; anything else `_get_bytes` raises
    (network, 429, other HTTP status, size cap) goes straight up.
    Raises `CapParseError` when the last attempt is rejected too.
    """
    attempt = 1
    timed_out = False
    server_errors = 0
    while True:
        try:
            body, origin = await _get_bytes(feed_url, _FEED_MAX_BYTES)
        except TimeoutException:
            if timed_out:
                raise
            timed_out = True  # a slow answer is asked once more
            await asyncio.sleep(_FEED_RETRY_PAUSE_SECONDS)
            continue
        except HTTPStatusError as exc:
            if exc.response.status_code not in _FEED_SERVER_ERROR_STATUSES:
                raise
            server_errors += 1
            if server_errors >= _FEED_SERVER_ERROR_ATTEMPTS:
                raise
            logger.info(
                "smn_alertas: feed answered HTTP %d (attempt %d of %d), asking again",
                exc.response.status_code,
                server_errors,
                _FEED_SERVER_ERROR_ATTEMPTS,
            )
            await asyncio.sleep(_FEED_SERVER_ERROR_PAUSE_SECONDS)
            continue
        if _is_no_alerts_page(body):
            return FeedItems(guids=(), skipped=0)
        listed = _html_feed_items(body, feed_url)
        if listed is not None:
            logger.info("smn_alertas: feed read from the HTML page: %d documents", len(listed.guids))
            return listed
        try:
            return parse_feed_items(body, feed_url)
        except CapParseError:
            # Only the index: it is public and its start shows what arrived instead.
            logger.warning(
                "smn_alertas: rejected feed response (attempt %d of %d): %s, %d bytes, starts %r",
                attempt,
                _FEED_ATTEMPTS,
                origin,
                len(body),
                body[:_REJECTED_PREVIEW_BYTES],
            )
            if attempt == 1:  # the retries get the same cached page
                _log_rejected_links(body)
            if attempt >= _FEED_ATTEMPTS:
                raise
        attempt += 1
        await asyncio.sleep(_FEED_RETRY_PAUSE_SECONDS)


async def _refresh(previous: _FeedState, passes: int = 1) -> _FeedState:
    """Read the RSS and download the CAP documents not cached yet. Returns the new state."""
    attempt = _monotonic()
    feed_url = settings.smn_cap_feed_url
    failures = previous.failures + 1  # counts this attempt if it turns out not clean
    try:
        feed = await _read_feed(feed_url)
    except Exception as exc:  # network, HTTP status, 429, size cap, not an RSS
        logger.warning(
            "smn_alertas: feed read failed: %s: %s", type(exc).__name__, str(exc)[:200]
        )
        delay = _retry_delay(failures, isinstance(exc, RateLimitedError))
        return replace(previous, next_attempt_at=attempt + delay, failures=failures)

    threshold = max(1, settings.smn_cap_content_failures_before_skip)
    listed = set(feed.guids)
    counts = {g: n for g, n in previous.content_failures.items() if g in listed}
    quarantined = {g for g, n in counts.items() if n >= threshold}
    cached = {g: previous.entries[g] for g in feed.guids if g in previous.entries}
    to_fetch = [g for g in feed.guids if g not in cached and g not in quarantined]
    restored = await _restore_documents(to_fetch)
    cached.update(restored)
    to_fetch = [g for g in to_fetch if g not in restored]
    downloads = await _download_documents(to_fetch, passes)
    await _store_documents(feed.guids, downloads.raw)

    for guid in downloads.fetched:
        counts.pop(guid, None)
    for guid, reason in downloads.content_failures.items():
        counts[guid] = counts.get(guid, 0) + 1
        if counts[guid] >= threshold:
            logger.warning(
                "smn_alertas: CAP document %s quarantined after %d content failures (%s)",
                _short(guid),
                counts[guid],
                reason,
            )
        else:
            logger.info(
                "smn_alertas: CAP document %s unusable (attempt %d of %d): %s",
                _short(guid),
                counts[guid],
                threshold,
                reason,
            )

    merged = {**cached, **downloads.fetched}
    transient = [
        g
        for g in to_fetch
        if g not in downloads.fetched and g not in downloads.content_failures
    ]
    undecided = [g for g, n in counts.items() if n < threshold]
    quarantined_count = sum(1 for n in counts.values() if n >= threshold)
    complete = feed.skipped == 0 and not transient and not undecided
    summary = (
        "smn_alertas: refresh %s: %d documents listed, %d usable, %d downloaded, "
        "%d quarantined, %d transient failures, %d content failures pending, "
        "%d feed items skipped, rate limited: %s"
    )
    log_args = (
        "complete" if complete else "incomplete",
        len(feed.guids),
        len(merged),
        len(to_fetch),
        quarantined_count,
        len(transient),
        len(undecided),
        feed.skipped,
        downloads.rate_limited,
    )
    if complete:
        logger.info(summary, *log_args)
        next_attempt_at, failures = attempt + settings.cache_ttl_smn_alertas_seconds, 0
    else:
        logger.warning(summary, *log_args)
        next_attempt_at = attempt + _retry_delay(failures, downloads.rate_limited)
    if not (transient and not undecided and feed.skipped == 0):  # not merely cut short
        kept, kept_at = {}, None
    elif previous.complete:
        kept, kept_at = previous.entries, previous.last_feed_ok
    else:
        kept, kept_at = previous.previous_complete, previous.previous_complete_at
    return _FeedState(
        entries={g: merged[g] for g in feed.guids if g in merged},
        next_attempt_at=next_attempt_at,
        last_feed_ok=attempt,
        complete=complete,
        failures=failures,
        content_failures=counts,
        previous_complete=kept,
        previous_complete_at=kept_at,
    )


def _refresh_due(state: _FeedState, now: float) -> bool:
    return state.next_attempt_at is None or now >= state.next_attempt_at


def _refresh_soon(state: _FeedState, now: float, horizonte: float | None) -> bool:
    """El refresco anticipado de la precarga. Solo tras una lectura limpia: con fallas manda la espera del reintento."""
    if horizonte is None or state.next_attempt_at is None or state.failures:
        return False
    return state.next_attempt_at - now < horizonte


def _refresh_needed(state: _FeedState, now: float) -> bool:
    return _refresh_due(state, now) or _refresh_soon(state, now, horizonte_de_refresco())


def _read_at(state: _FeedState) -> float | None:
    """When the read that answers for this state was made."""
    return state.last_feed_ok if state.complete else state.previous_complete_at


def _is_available(state: _FeedState, now: float) -> bool:
    read_at = _read_at(state)
    # `previous_complete_at` is None unless the current read was only cut short.
    if read_at is None:
        return False
    limit = max(
        settings.smn_cap_stale_max_seconds, settings.cache_ttl_smn_alertas_seconds
    )
    return now - read_at <= limit


def _to_minute(moment: datetime | None) -> datetime | None:
    """`moment` rounded to the nearest minute: the SMN ends alerts at :59:59 and often emits copies a second apart."""
    if moment is None:
        return None
    return (moment + timedelta(seconds=30)).replace(second=0, microsecond=0)


def _same_alert(alerta: SmnAlerta) -> tuple[object, ...]:
    """What makes two published documents the same alert: the SMN publishes one document per zone, same text."""
    digest = hashlib.sha256(alerta.descripcion.encode("utf-8")).hexdigest()
    return (
        alerta.nivel,
        alerta.tipo,
        _to_minute(alerta.fecha_desde),
        _to_minute(alerta.fecha_hasta),
        digest,
    )


def _merge_areas(first: SmnArea | None, second: SmnArea | None) -> SmnArea | None:
    """Both areas in one: descriptions joined with "; " and geocodes concatenated, nothing repeated."""
    if first is None or second is None:
        return first or second
    names = dict.fromkeys(
        part
        for area in (first, second)
        for part in (area.descripcion or "").split("; ")
        if part
    )
    codes = dict.fromkeys((c.nombre, c.valor) for area in (first, second) for c in area.codigos)
    return SmnArea(
        descripcion="; ".join(names) or None,
        codigos=[SmnGeocode(nombre=n, valor=v) for n, v in codes],
    )


def _merge_copies(kept: SmnAlerta, other: SmnAlerta) -> SmnAlerta:
    """The alert once: the earliest start of the copies and the union of their areas."""
    starts = [m for m in (kept.fecha_desde, other.fecha_desde) if m is not None]
    return kept.model_copy(
        update={
            "fecha_desde": min(starts) if starts else None,
            "area": _merge_areas(kept.area, other.area),
        }
    )


def _select_alerts(
    entries: Mapping[str, CapAlert],
    now: datetime,
    lat: float | None,
    lon: float | None,
) -> list[SmnAlerta]:
    selected: dict[tuple[object, ...], SmnAlerta] = {}
    for entry in entries.values():
        if entry.status.lower() != "actual":
            continue
        expires = entry.alerta.fecha_hasta
        if expires is not None and expires < now:
            continue
        if lat is not None and lon is not None:
            if not any(point_in_polygon(lat, lon, poly) for poly in entry.polygons):
                continue
        key = _same_alert(entry.alerta)
        selected[key] = _merge_copies(selected[key], entry.alerta) if key in selected else entry.alerta
    return list(selected.values())


def _respuesta(
    state: _FeedState, available: bool, now: datetime, lat: float | None, lon: float | None
) -> SmnAlertasResponse:
    """La respuesta pública a partir de un estado ya leído; la comparten `get_smn_alertas` y `peek_smn_alertas`."""
    if not available:
        return SmnAlertasResponse(alertas=[], available=False, fetched_at=now)
    return SmnAlertasResponse(
        # `previous_complete` is empty unless the current read was cut short.
        alertas=_select_alerts({**state.previous_complete, **state.entries}, now, lat, lon),
        available=True,
        fetched_at=now,
    )


def peek_smn_alertas(
    lat: float | None = None, lon: float | None = None, now: datetime | None = None
) -> SmnAlertasResponse:
    """Lo que `get_smn_alertas` contestaría con lo que YA está en memoria, sin refrescar el feed ni esperar el candado.

    Para quien no puede provocar un pedido al SMN (el asistente). El feed se mantiene fresco con las páginas y con la
    corrida de avisos cada 30 min. `available=False` = el feed no está verificado ("no sé"), nunca "no hay avisos".
    `now` (con zona horaria) es la hora con la que se descartan los avisos vencidos; por defecto, la de ahora. Es síncrona
    y no levanta.
    """
    return _respuesta(_state, _is_available(_state, _monotonic()), now or _utcnow(), lat, lon)


def _serve_while_refreshing(state: _FeedState, now: float) -> bool:
    read_at = _read_at(state)
    return read_at is not None and now - read_at <= _SWR_MAX_AGE_SECONDS


async def _refresh_if_due(passes: int) -> _FeedState:
    global _state
    async with _cache_lock:
        if _refresh_needed(_state, _monotonic()):
            _state = await _refresh(_state, passes)
        return _state


def _refresh_in_background() -> None:
    """At most one background refresh at a time; the task is kept referenced until it ends."""
    global _refresh_task
    if _refresh_task is not None and not _refresh_task.done():
        return

    def _report_failure(task: asyncio.Task) -> None:
        if not task.cancelled() and task.exception() is not None:
            logger.warning("smn_alertas: background refresh failed: %s", type(task.exception()).__name__)

    _refresh_task = asyncio.create_task(_refresh_if_due(1))
    _refresh_task.add_done_callback(_report_failure)


async def get_smn_alertas(
    lat: float | None = None, lon: float | None = None, *, passes: int = 1, allow_stale: bool = True
) -> SmnAlertasResponse:
    """
    Active SMN alerts, optionally only those whose area contains (lat, lon).

    Alerts that expired or whose CAP status is not "Actual" are dropped; alerts that
    start later are kept. `available=False` (with an empty list) means we could not
    verify the feed — see the module docstring. Never raises.

    With `allow_stale`, a refresh that is due does not make the caller wait while the last read is at most
    `_SWR_MAX_AGE_SECONDS` old: that read is answered and the feed is read in the background.
    """
    now = _utcnow()

    state, mono = _state, _monotonic()
    anticipado = horizonte_de_refresco() is not None
    if allow_stale and not anticipado and _refresh_due(state, mono) and _serve_while_refreshing(state, mono):
        _refresh_in_background()
        cache_status.record(True)
    else:
        cache_status.record(not _refresh_due(state, mono))
        # Sin nada que refrescar no se toma el candado: la precarga puede tenerlo mientras adelanta la lectura.
        if _refresh_needed(state, mono):
            state = await _refresh_if_due(passes)

    return _respuesta(state, _is_available(state, _monotonic()), now, lat, lon)


async def get_smn_alertas_en_corrida(
    lat: float | None = None, lon: float | None = None
) -> SmnAlertasResponse:
    """`get_smn_alertas` for the alert run: a refresh may take several passes over the documents."""
    return await get_smn_alertas(lat, lon, passes=_RUN_PASSES, allow_stale=False)
