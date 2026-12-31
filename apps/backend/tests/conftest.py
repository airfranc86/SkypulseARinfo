"""Fixtures comunes para toda la suite."""
from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
from dataclasses import dataclass

import httpx
import pytest
import pytest_asyncio
import respx
from httpx import AsyncClient, ASGITransport

from app.main import app
import app.core.http_client as _http_client_module


# ---------------------------------------------------------------------------
# Payloads de ejemplo — basados en la estructura real de cada API
# ---------------------------------------------------------------------------

# Estructura real de la API SMN: campos meteo bajo la clave "weather".
# "date" se mantiene en raíz para el test de parseo UTC (legacy field).
SMN_SAMPLE_PAYLOAD = [
    {
        "name": "CÓRDOBA AEROPUERTO",
        "lat": -31.323,
        "lon": -64.208,
        "date": "2024-01-15 14:00",
        "weather": {
            "temp": "22",
            "humidity": "55",
            "wind_speed": "15",
            "wind_deg": "270",
            "pressure": "1013",
            "description": "Despejado",
        },
    },
    {
        "name": "VILLA MARÍA",
        "lat": -32.407,
        "lon": -63.243,
        "date": "2024-01-15 14:00",
        "weather": {
            "temp": "21",
            "humidity": "60",
            "wind_speed": "10",
            "wind_deg": "180",
            "pressure": "1012",
            "description": "Parcialmente nublado",
        },
    },
    {
        "name": "SANTIAGO DEL ESTERO",
        "lat": -27.783,
        "lon": -64.267,
        "date": "2024-01-15 14:00",
        "weather": {
            "temp": "30",
            "humidity": "40",
            "wind_speed": "8",
            "wind_deg": "90",
            "pressure": "1008",
            "description": "Soleado",
        },
    },
]

OPENMETEO_SAMPLE_PAYLOAD = {
    "latitude": -31.4,
    "longitude": -64.2,
    "timezone": "America/Argentina/Buenos_Aires",
    "current": {
        "time": "2024-01-15T14:00",
        "temperature_2m": 23.5,
        "relative_humidity_2m": 52,
        "apparent_temperature": 22.1,
        "surface_pressure": 1014.2,
        "wind_speed_10m": 18.0,
        "wind_direction_10m": 270,
        "precipitation": 0.0,
        "cloud_cover": 10,
        "weather_code": 0,
    },
    "current_units": {
        "temperature_2m": "°C",
        "wind_speed_unit": "km/h",
    },
}


# ---------------------------------------------------------------------------
# Limpiar caches entre tests para garantizar aislamiento
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def clear_smn_cache():
    """Limpia el TTLCache global de SMN y su caché negativo de fallos antes de cada test."""
    import app.services.smn as smn_module
    smn_module._station_cache.clear()
    smn_module._failure_backoff_until = 0.0
    yield
    smn_module._station_cache.clear()
    smn_module._failure_backoff_until = 0.0


@pytest.fixture
def smn_enabled(monkeypatch):
    """Enciende `settings.smn_enabled` (apagado por defecto desde FRA-319) para tests del camino SMN."""
    from app.core.config import settings
    monkeypatch.setattr(settings, "smn_enabled", True)


@pytest.fixture(autouse=True)
def no_daily_consensus_for_tools(monkeypatch):
    """Ropa y auto piden también el consenso diario (la máxima de Previsión): acá no hay, y ninguna prueba sale a la red.

    Las pruebas que lo necesitan lo reemplazan en `app.routers.tools.get_multi_model_daily`.
    """
    async def none(*_args, **_kwargs):
        return None

    monkeypatch.setattr("app.routers.tools.get_multi_model_daily", none)


@pytest.fixture(autouse=True)
def clear_openmeteo_caches():
    """Limpia los tres buckets de caché de Open-Meteo antes y después de cada test."""
    import app.services.openmeteo as om_module
    om_module._CACHE_CURRENT.clear()
    om_module._CACHE_FORECAST.clear()
    om_module._CACHE_NOWCAST.clear()
    yield
    om_module._CACHE_CURRENT.clear()
    om_module._CACHE_FORECAST.clear()
    om_module._CACHE_NOWCAST.clear()


@pytest.fixture(autouse=True)
def reset_openmeteo_resilience_state():
    """Reinicia la pausa ante el 429 y las memorias de las copias en Redis (globales al proceso).

    Sin esto, un test que provoque un 429 dejaría el módulo en pausa para los siguientes.
    """
    import app.services.openmeteo as om_module
    from app.core import rate_limit_pause

    def _reset() -> None:
        rate_limit_pause.openmeteo_pause.reset()
        for store in om_module._LAST_GOOD_STORES:
            store.reset()

    _reset()
    yield
    _reset()


@pytest.fixture(autouse=True)
def clear_metar_observation_cache():
    """Limpia la caché única del METAR de AWC (Niebla y "ahora" del dashboard) antes y después de cada test."""
    from app.services.reportes_aeronauticos.awc_metar import metar_entries_cache
    metar_entries_cache.clear()
    yield
    metar_entries_cache.clear()


class _MetarCacheClock:
    """Hand-driven clock for the TTL stores of the shared AWC METAR cache (`now` is in seconds)."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def metar_clock(monkeypatch):
    """Rebuild the three TTL stores of the shared AWC METAR cache with the SAME ttl but a clock the test drives.

    Advancing `metar_clock.now` by N seconds plays the passage of N real seconds for the cache, which the
    tests that pass a logical `now` to the services cannot do by themselves.
    """
    from cachetools import TTLCache

    from app.services.reportes_aeronauticos.awc_metar import metar_entries_cache

    clock = _MetarCacheClock()
    for name in ("_cache", "_failure_cache", "_stale_cache"):
        old = getattr(metar_entries_cache, name)
        monkeypatch.setattr(metar_entries_cache, name, TTLCache(maxsize=old.maxsize, ttl=old.ttl, timer=clock))
    return clock


@pytest.fixture(autouse=True)
def reset_awc_protection_state():
    """Fresh TAF caches, 429 pause and call budget of AWC (all global to the process) around each test."""
    from app.core.rate_limit_pause import awc_pause
    from app.services.reportes_aeronauticos import awc_budget
    from app.services.reportes_aeronauticos.taf import clear_taf_cache

    def _reset() -> None:
        awc_pause.reset()
        awc_budget._reset_for_tests()
        clear_taf_cache()

    _reset()
    yield
    _reset()


@pytest.fixture
def taf_clock(monkeypatch):
    """Rebuild the TTL stores of the TAF caches (entries, failures, stale copy, "no TAF") with a clock the test drives.

    Same ttl as the real ones: advancing `taf_clock.now` by N seconds plays the passage of N real seconds.
    """
    from cachetools import TTLCache

    from app.services.reportes_aeronauticos import taf as taf_module

    clock = _MetarCacheClock()
    for name in ("_cache", "_failure_cache", "_stale_cache"):
        old = getattr(taf_module._taf_cache, name)
        monkeypatch.setattr(taf_module._taf_cache, name, TTLCache(maxsize=old.maxsize, ttl=old.ttl, timer=clock))
    old_no_taf = taf_module._no_taf_cache
    monkeypatch.setattr(
        taf_module, "_no_taf_cache", TTLCache(maxsize=old_no_taf.maxsize, ttl=old_no_taf.ttl, timer=clock)
    )
    return clock


@pytest.fixture
def awc_fixtures():
    """Factory that swaps the AWC source for an in-memory `FixtureAwcSource`.

    `awc_fixtures(metar={icao: json}, taf={icao: json}, fail=False)` installs it and returns it (its
    `calls` list records every request). The source that was active is put back after the test.
    """
    from app.services.reportes_aeronauticos import awc
    from tests.awc_fixture_source import FixtureAwcSource

    original = awc.get_source()

    def install(*, metar=None, taf=None, fail: bool = False) -> FixtureAwcSource:
        source = FixtureAwcSource(metar=metar, taf=taf, fail=fail)
        awc.set_source(source)
        return source

    yield install
    awc.set_source(original)


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        "live_current_observation: el dashboard pide de verdad el METAR (respx) y el Open-Meteo "
        "current en vez de los dobles por defecto",
    )
    config.addinivalue_line(
        "markers",
        "live_hourly_ecmwf: el dashboard pide de verdad la serie horaria ECMWF (respx) en vez del "
        "doble por defecto",
    )


@pytest.fixture(autouse=True)
def stub_dashboard_current_observation(request: pytest.FixtureRequest, monkeypatch):
    """Dobles por defecto para las dos llamadas nuevas del dashboard (FRA-320).

    Los tests del dashboard parchean `aggregate_current` y el pronóstico, pero no sabían de la
    observación METAR ni de la ráfaga de Open-Meteo `current`: sin este doble saldrían a la red de
    verdad. Los tests marcados `live_current_observation` los ejercitan (con respx o parches propios).
    """
    if request.node.get_closest_marker("live_current_observation") is not None:
        return
    from unittest.mock import AsyncMock

    from app.services.metar_observation import MetarSelection

    unavailable = MetarSelection(
        reason="metar_unavailable", icao="", name="", distance_km=0.0, observation=None
    )
    monkeypatch.setattr(
        "app.routers.weather.get_nearest_metar_observation",
        AsyncMock(return_value=unavailable),
    )
    monkeypatch.setattr("app.routers.weather.get_openmeteo_current", AsyncMock(return_value=None))


@pytest.fixture(autouse=True)
def stub_dashboard_hourly_ecmwf(request: pytest.FixtureRequest, monkeypatch):
    """Doble por defecto para la serie horaria ECMWF del dashboard (FRA-363).

    Los tests del dashboard parchean `get_hourly_forecast_ext` pero no sabían del segundo pedido a
    Open-Meteo: sin este doble saldrían a la red. Devuelve None (ECMWF caído): el dashboard sirve la
    serie best_match tal cual, que es lo que esos tests ya esperaban. Los tests marcados
    `live_hourly_ecmwf` ejercitan la llamada real (con respx); los de `test_openmeteo_hourly_ecmwf.py`
    parchean `get_hourly_forecast_ecmwf` con sus propios valores.
    """
    if request.node.get_closest_marker("live_hourly_ecmwf") is not None:
        return
    from unittest.mock import AsyncMock

    monkeypatch.setattr("app.routers.weather.get_hourly_forecast_ecmwf", AsyncMock(return_value=None))


# ---------------------------------------------------------------------------
# Caché de EMSC entre tests
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def clear_emsc_cache():
    """Limpia el TTLCache de EMSC antes y después de cada test."""
    import app.services.emsc as emsc_module
    emsc_module._event_cache.clear()
    yield
    emsc_module._event_cache.clear()


# ---------------------------------------------------------------------------
# CheckWX: process-wide state (caches, failure memo, in-flight calls, call
# bucket) isolated per test, plus a hand-driven clock and a counter fixture.
# ---------------------------------------------------------------------------

class FakeClock:
    """Monotonic clock a test advances by hand (CheckWX TTLs and call bucket)."""

    def __init__(self, start: float = 1_000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture(autouse=True)
def reset_checkwx_state():
    """Clear every CheckWX in-process state before and after each test."""
    import app.services.checkwx as checkwx_module
    checkwx_module._reset_for_tests()
    yield
    checkwx_module._reset_for_tests()


@pytest.fixture(autouse=True)
def relax_checkwx_client_share(monkeypatch):
    """The per-client share of new CheckWX calls has its own tests (test_checkwx_client_share.py).

    Every other test calls the service without a client key, which is ONE shared anonymous client, so it
    gets a share that nobody exhausts.
    """
    import app.core.config as cfg
    monkeypatch.setattr(cfg.settings, "checkwx_new_calls_per_client_per_minute", 10_000, raising=False)


@pytest.fixture
def checkwx_clock(monkeypatch) -> FakeClock:
    """Replace the CheckWX clock (caches, failure TTL, call bucket) with a manual one."""
    import app.services.checkwx as checkwx_module
    clock = FakeClock()
    monkeypatch.setattr(checkwx_module, "_now", clock)
    return clock


@pytest.fixture
def checkwx_counter(monkeypatch):
    """API key configured and a fresh in-memory quota counter wired into the service."""
    import app.core.config as cfg
    import app.services.checkwx as checkwx_module
    from app.core.counter import MemoryCounter

    monkeypatch.setattr(cfg.settings, "checkwx_api_key", "test-key", raising=False)
    monkeypatch.setattr(cfg.settings, "checkwx_daily_limit", 198, raising=False)
    counter = MemoryCounter()
    checkwx_module.set_counter(counter)
    yield counter
    checkwx_module.set_counter(None)  # type: ignore[arg-type]


@pytest.fixture
def checkwx_roomy_bucket(monkeypatch):
    """Lift the per-minute cap on new CheckWX calls (it has its own tests in test_checkwx_call_budget.py)."""
    import app.core.config as cfg
    monkeypatch.setattr(cfg.settings, "checkwx_new_calls_per_minute", 10_000, raising=False)


@pytest.fixture
def fresh_rate_limit():
    """Reset the shared per-IP rate limiter around a test that sends several requests to /api/metar."""
    from app.core.rate_limit import limiter
    limiter.reset()
    yield
    limiter.reset()


def checkwx_payload(kind: str, icao: str) -> dict:
    """Minimal CheckWX body for one station (the service passes it through untouched)."""
    return {"results": 1, "data": [{"icao": icao, "raw_text": f"{kind.upper()} {icao} 011200Z 24010KT 9999"}]}


class FakeCheckWX:
    """Scripted CheckWX upstream: counts every call, can delay it, and fails chosen stations.

    An outcome is 200 (default), an HTTP status code, an Exception instance to raise
    (timeouts, network errors), "bad_json" (a 200 whose body is not JSON) or "not_an_object"
    (a 200 whose JSON is not an object).
    """

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.delay = 0.0
        self.active = 0
        self.max_active = 0
        self.default_outcome: object = 200
        self.router = None
        self._outcomes: dict[tuple[str, str], object] = {}

    def set(self, icao: str, outcome: object, kind: str = "metar") -> None:
        self._outcomes[(kind, icao)] = outcome

    def count(self, kind: str | None = None, icao: str | None = None) -> int:
        return sum(1 for k, i in self.calls if kind in (None, k) and icao in (None, i))

    async def handle(self, request):
        _, kind, icao, *_ = request.url.path.split("/")
        self.calls.append((kind, icao))
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            if self.delay:
                await asyncio.sleep(self.delay)
        finally:
            self.active -= 1
        outcome = self._outcomes.get((kind, icao), self.default_outcome)
        if isinstance(outcome, Exception):
            raise outcome
        if outcome == "bad_json":
            return httpx.Response(200, content=b"<html>not json</html>")
        if outcome == "not_an_object":
            return httpx.Response(200, json=["unexpected"])
        if outcome == 200:
            return httpx.Response(200, json=checkwx_payload(kind, icao))
        return httpx.Response(int(outcome), json={"error": "upstream"})


@pytest.fixture
def checkwx_upstream():
    """Intercept every CheckWX URL with a FakeCheckWX (no real network is ever touched)."""
    fake = FakeCheckWX()
    with respx.mock(assert_all_called=False) as router:
        fake.router = router  # a test that also needs a fake Upstash adds its routes here (one active router)
        router.get(url__regex=r"^https://api\.checkwx\.com/(metar|taf)/[A-Z0-9]{4}(/decoded)?$").mock(
            side_effect=fake.handle
        )
        yield fake


# ---------------------------------------------------------------------------
# Cliente async para el router FastAPI (httpx >= 0.23 usa ASGITransport)
# ---------------------------------------------------------------------------

@pytest_asyncio.fixture
async def async_client() -> AsyncGenerator[AsyncClient, None]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client


# ---------------------------------------------------------------------------
# Singleton httpx client — inicializado para tests que usan get_client()
# directamente (ej. test_openmeteo.py). respx.mock() intercepta el transport
# del cliente, por lo que necesitamos que el singleton use MockTransport.
# ---------------------------------------------------------------------------

@pytest_asyncio.fixture(autouse=True)
async def init_shared_http_client():
    """Inicializa el singleton httpx para tests que llaman get_client() directamente.

    respx.mock() intercepta a nivel de MockRouter global — el singleton necesita
    ser un AsyncClient normal; respx lo intercepta automáticamente cuando está
    activo como context manager durante el test.
    """
    client = AsyncClient()
    _http_client_module._client = client
    yield
    await client.aclose()
    _http_client_module._client = None


# ---------------------------------------------------------------------------
# Upstash falso con estado — para los tests de alertas push (FRA-353)
# ---------------------------------------------------------------------------

FAKE_UPSTASH_URL = "https://fake-upstash.io"
FAKE_UPSTASH_TOKEN = "test-token"


class FakeUpstash:
    """Upstash REST falso: entiende los comandos que van en el cuerpo JSON (`["SET", ...]`).

    Guarda cada pedido para que los tests afirmen qué se mandó y a qué URL, y puede simular una caída.
    """

    def __init__(self) -> None:
        self.strings: dict[str, str] = {}
        self.ttls: dict[str, int] = {}
        self.sets: dict[str, set[str]] = {}
        self.hashes: dict[str, dict[str, str]] = {}  # HINCRBY/HGETALL (the daily counters of FRA-360)
        self.commands: list[list[str]] = []
        self.requests: list = []
        self.down = False

    def fill_ids(self, count: int, key: str = "alertas:ids") -> None:
        """Llena un set con `count` ids sintéticos (para probar el tope sin 5.000 pedidos)."""
        self.sets[key] = {f"relleno-{i:016d}" for i in range(count)}

    def handle(self, request):
        import json

        import httpx

        self.requests.append(request)
        if self.down:
            raise httpx.ConnectError("upstash caído")
        if request.content:
            command = json.loads(request.content)
        else:
            # `UpstashRedis._call` (setnx_ex, incr...) manda el comando en la ruta: POST /SET/clave/1/NX/EX/60.
            from urllib.parse import unquote

            command = [
                unquote(parte) for parte in request.url.path.strip("/").split("/")
            ]
        self.commands.append(command)
        name, *args = command
        return httpx.Response(200, json={"result": self._run(name.upper(), args)})

    def _run(self, name: str, args: list[str]):
        if name == "GET":
            return self.strings.get(args[0])
        if name == "SET":
            opciones = [a.upper() for a in args[2:]]
            if "NX" in opciones and args[0] in self.strings:
                return None  # SET ... NX sobre una clave que ya existe: Upstash responde null
            self.strings[args[0]] = args[1]
            if "EX" in opciones:
                self.ttls[args[0]] = int(args[2:][opciones.index("EX") + 1])
            return "OK"
        if name == "DEL":
            removed = self.strings.pop(args[0], None) is not None or self.hashes.pop(args[0], None) is not None
            self.ttls.pop(args[0], None)
            return int(removed)
        if name == "HINCRBY":
            campos = self.hashes.setdefault(args[0], {})
            campos[args[1]] = str(int(campos.get(args[1], "0")) + int(args[2]))
            return int(campos[args[1]])
        if name == "HGETALL":  # Upstash answers a flat list [field, value, field, value, ...]; a missing key is []
            return [parte for campo, valor in self.hashes.get(args[0], {}).items() for parte in (campo, valor)]
        if name == "SADD":
            members = self.sets.setdefault(args[0], set())
            before = len(members)
            members.update(args[1:])
            return len(members) - before
        if name == "SREM":
            members = self.sets.get(args[0], set())
            before = len(members)
            members.difference_update(args[1:])
            return before - len(members)
        if name == "EXPIRE":
            clave, segundos, *opciones = args
            existe = clave in self.strings or clave in self.sets or clave in self.hashes
            if not existe or ("NX" in [o.upper() for o in opciones] and clave in self.ttls):
                return 0
            self.ttls[clave] = int(segundos)
            return 1
        if name == "SCARD":
            return len(self.sets.get(args[0], set()))
        if name == "SMEMBERS":
            return sorted(self.sets.get(args[0], set()))
        raise AssertionError(f"comando no soportado por FakeUpstash: {name}")


@pytest.fixture
def fake_upstash():
    """Mock respx de Upstash + el estado en memoria. Todo pedido a otro host falla (assert_all_mocked)."""
    fake = FakeUpstash()
    with respx.mock(assert_all_called=False) as router:
        router.post(url__startswith=FAKE_UPSTASH_URL).mock(side_effect=fake.handle)
        yield fake


@pytest.fixture
def alertas_redis(fake_upstash):
    """Deja un `UpstashRedis` apuntando al falso como el handle que usan los endpoints de alertas."""
    from app.core.upstash import UpstashRedis, configure_redis

    redis = UpstashRedis(FAKE_UPSTASH_URL, FAKE_UPSTASH_TOKEN)
    configure_redis(redis)
    yield redis
    configure_redis(None)


# ---------------------------------------------------------------------------
# Web Push falso — para los tests de envío de alertas push (FRA-354)
#
# Ninguna clave se escribe en el repo: la clave VAPID y las claves de cada "navegador" se generan al
# correr cada test. `pywebpush` corre de verdad (cifra y firma); solo la capa HTTP está reemplazada.
# ---------------------------------------------------------------------------

ENDPOINT_FCM = "https://fcm.googleapis.com/fcm/send/SECRETO-ENDPOINT-fcm-0001"
ENDPOINT_MOZILLA = (
    "https://updates.push.services.mozilla.com/wpush/v2/SECRETO-ENDPOINT-moz-0001"
)
ENDPOINT_APPLE = "https://web.push.apple.com/SECRETO-ENDPOINT-apple-0001"


class FakePushHttp:
    """Doble de `HTTPAdapter.send`: guarda cada pedido que haría `requests` y responde lo que se le diga.

    `requests` guarda los `PreparedRequest` (URL, cabeceras, cuerpo ya cifrado) y `timeouts` el timeout con
    que se pidió cada uno. Por defecto responde 201, como un servicio push que aceptó el mensaje.
    """

    def __init__(self) -> None:
        self.requests: list = []
        self.timeouts: list = []
        self.respuesta: tuple[int, dict[str, str], str] = (201, {}, "")
        self.error: Exception | None = None

    def responder(
        self, status: int, cabeceras: dict[str, str] | None = None, cuerpo: str = ""
    ) -> None:
        self.respuesta = (status, cabeceras or {}, cuerpo)
        self.error = None

    def fallar(self, error: Exception) -> None:
        self.error = error

    def send(self, request, **kwargs):
        import io

        import requests

        self.requests.append(request)
        self.timeouts.append(kwargs.get("timeout"))
        if self.error is not None:
            raise self.error
        status, cabeceras, cuerpo = self.respuesta
        respuesta = requests.Response()
        respuesta.status_code = status
        respuesta.headers.update(cabeceras)
        respuesta.url = request.url
        respuesta.reason = "Respuesta falsa"
        respuesta.request = request
        respuesta.encoding = "utf-8"
        respuesta._content = cuerpo.encode()
        respuesta._content_consumed = True
        respuesta.raw = io.BytesIO(cuerpo.encode())
        return respuesta


@pytest.fixture
def push_http(monkeypatch):
    """Corta la red de `pywebpush`/`requests`: todo pedido push va a un `FakePushHttp`."""
    import requests.adapters

    fake = FakePushHttp()
    monkeypatch.setattr(
        requests.adapters.HTTPAdapter,
        "send",
        lambda _adaptador, request, **kwargs: fake.send(request, **kwargs),
    )
    return fake


@dataclass(frozen=True)
class VapidEfimera:
    # 32 bytes en base64url: el formato corto que se carga en Render.
    privada: str
    # Punto sin comprimir en base64url: el `applicationServerKey` del navegador.
    publica: str
    pem: str


def nueva_clave_vapid() -> VapidEfimera:
    from cryptography.hazmat.primitives import serialization
    from py_vapid import Vapid
    from py_vapid.utils import b64urlencode

    vapid = Vapid()
    vapid.generate_keys()
    privada = vapid.private_key.private_numbers().private_value.to_bytes(32, "big")
    publica = vapid.public_key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    return VapidEfimera(
        privada=b64urlencode(privada),
        publica=b64urlencode(publica),
        pem=vapid.private_pem().decode(),
    )


@pytest.fixture
def vapid_efimera(monkeypatch) -> VapidEfimera:
    """Una clave VAPID nueva por test, ya cargada en `settings` (con el `sub` de producción)."""
    from app.core.config import settings

    clave = nueva_clave_vapid()
    monkeypatch.setattr(settings, "vapid_private_key", clave.privada)
    monkeypatch.setattr(settings, "vapid_subject", "https://skypulse-ar.vercel.app")
    return clave


@dataclass(frozen=True)
class ReceptorPush:
    """El "navegador": su suscripción y las claves con las que podría descifrar lo que le llega."""

    endpoint: str
    p256dh: str
    auth: str
    clave_privada: object
    secreto_auth: bytes


def nuevo_receptor(endpoint: str = ENDPOINT_FCM) -> ReceptorPush:
    import base64
    import os

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    def b64(datos: bytes) -> str:
        return base64.urlsafe_b64encode(datos).decode().rstrip("=")

    clave = ec.generate_private_key(ec.SECP256R1())
    publica = clave.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    secreto = os.urandom(16)
    return ReceptorPush(endpoint, b64(publica), b64(secreto), clave, secreto)


@dataclass(frozen=True)
class SuscripcionGuardada:
    id: str
    registro: str  # el JSON tal cual quedó en Upstash
    receptor: ReceptorPush
    zona: str


@pytest_asyncio.fixture
async def suscribir(alertas_redis, fake_upstash):
    """Fábrica: guarda una suscripción real (claves válidas) con `alta` y devuelve id, registro y claves."""
    from app.services.alertas import suscripcion as svc

    async def _suscribir(
        endpoint: str = ENDPOINT_FCM, zona: str = "cordoba"
    ) -> SuscripcionGuardada:
        receptor = nuevo_receptor(endpoint)
        sub_id = await svc.alta(
            alertas_redis,
            svc.Suscripcion(
                endpoint=receptor.endpoint,
                p256dh=receptor.p256dh,
                auth=receptor.auth,
                zona=zona,
            ),
        )
        registro = fake_upstash.strings[f"alertas:sub:{sub_id}"]
        return SuscripcionGuardada(sub_id, registro, receptor, zona)

    return _suscribir


@pytest.fixture
def frozen_ar_today():
    """Argentine "today" of the dashboard builder fixed at 2026-05-20, the date the fixtures start on.

    `build_7d_forecast` drops past days, and the fixtures use fixed dates: without this they would
    all be in the past. A `datetime` subclass keeps `fromisoformat` and the rest working.
    """
    from datetime import datetime as real_datetime
    from unittest.mock import patch

    class _FrozenDatetime(real_datetime):
        @classmethod
        def now(cls, tz=None):
            fixed = real_datetime(2026, 5, 20, 12, 0)
            return fixed.replace(tzinfo=tz) if tz is not None else fixed

    with patch("app.services.dashboard_builder.datetime", _FrozenDatetime):
        yield


# ---------------------------------------------------------------------------
# Open-Meteo call budget (a share per client + a global cap): state isolated per test and a hand-driven
# clock. The budget has its own tests in test_openmeteo_budget.py and test_openmeteo_budget_e2e.py.
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def reset_openmeteo_budget():
    """Fresh budget buckets, refusal counters and log throttle around each test, and no client key."""
    from app.core.client_context import set_client_key
    from app.services import openmeteo_budget

    openmeteo_budget._reset_budget_for_tests()
    set_client_key(None)  # a sync test that forgot to clean up cannot leak its key into the next one
    yield
    openmeteo_budget._reset_budget_for_tests()


@pytest.fixture(autouse=True)
def reset_openmeteo_source():
    """The real HTTP source of Open-Meteo around each test: a test that installed a fake must not leak it."""
    from app.services import openmeteo_source

    openmeteo_source.set_source(openmeteo_source.HttpOpenMeteoSource())
    yield
    openmeteo_source.set_source(openmeteo_source.HttpOpenMeteoSource())


@pytest.fixture
def openmeteo_budget_clock(monkeypatch) -> FakeClock:
    """Replace the clock of the Open-Meteo budget (buckets and log throttle) with a manual one."""
    from app.services import openmeteo_budget
    clock = FakeClock()
    monkeypatch.setattr(openmeteo_budget, "_budget_now", clock)
    return clock


@pytest.fixture
def awc_budget_clock(monkeypatch) -> FakeClock:
    """Replace the clock of the AWC call budget (buckets and log throttle) with a manual one."""
    from app.services.reportes_aeronauticos import awc_budget
    clock = FakeClock()
    monkeypatch.setattr(awc_budget, "_budget_now", clock)
    return clock


@pytest.fixture(autouse=True)
def swr_off_by_default(request, monkeypatch):
    """La suite ejercita el pedido, el fallo y los TTL sin stale-while-revalidate; los tests marcados `swr` lo dejan puesto."""
    from cachetools import TTLCache

    from app.services import checkwx, oavv, openmeteo, smn_alertas
    from app.services.reportes_aeronauticos import awc_metar, taf

    oavv.reset_cache()
    smn_alertas.reset_cache()
    if request.node.get_closest_marker("swr") is None:
        for cache in (openmeteo._CACHE_CURRENT, openmeteo._CACHE_FORECAST, openmeteo._CACHE_NOWCAST,
                      awc_metar.metar_entries_cache, taf._taf_cache):
            monkeypatch.setattr(cache, "_swr_ttl", None)
        monkeypatch.setattr(smn_alertas, "_SWR_MAX_AGE_SECONDS", -1.0)
        monkeypatch.setattr(oavv, "SWR_MAX_AGE_SECONDS", -1)
        monkeypatch.setattr(oavv, "PARTIAL_SWR_MAX_AGE_SECONDS", -1)
        for name in ("_metar_last", "_taf_last"):
            monkeypatch.setattr(checkwx, name, TTLCache(maxsize=1, ttl=0))
    yield
