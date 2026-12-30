"""Una copia vencida pero aceptable se devuelve SIN esperar a la fuente externa, que se consulta en segundo plano.

En cada caso la segunda consulta a la fuente queda trabada en un `Event` que nadie abre antes de la respuesta: si la
lectura esperara a la fuente, `_sin_esperar` vencería.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import httpx
import pytest
import respx
from cachetools import TTLCache

import app.core.cache_status as cache_status
import app.services.checkwx as checkwx
import app.services.oavv as oavv
import app.services.openmeteo as openmeteo
import app.services.openmeteo_source as om_source
import app.services.smn_alertas as smn
from app.core.cache import Persisted, SingleFlightCache
from app.core.counter import MemoryCounter
from app.services.reportes_aeronauticos import awc_metar, taf
from tests.test_oavv_sin_datos import _GREEN_PNG, _ALERT_URL
from tests.test_smn_alertas import RIO_CUARTO, STORM_SEVERE, _doc_route, _feed_response, _FEED_URL

pytestmark = pytest.mark.swr


async def _sin_esperar(coro):
    return await asyncio.wait_for(coro, timeout=2.0)


class _Reloj:
    def __init__(self) -> None:
        self.t = 1000.0

    def __call__(self) -> float:
        return self.t


class _Fuente:
    """Cada llamada devuelve el valor siguiente; desde la segunda espera a `abrir`."""

    def __init__(self, *valores) -> None:
        self.valores = list(valores)
        self.llamadas = 0
        self.abrir = asyncio.Event()

    async def __call__(self):
        self.llamadas += 1
        if self.llamadas > 1:
            await self.abrir.wait()
        valor = self.valores[min(self.llamadas, len(self.valores)) - 1]
        if isinstance(valor, Exception):
            raise valor
        return valor


def _cache(reloj: _Reloj, **kwargs) -> SingleFlightCache:
    cache: SingleFlightCache = SingleFlightCache(maxsize=8, ttl=60, swr_ttl=300, stale_ttl=600, **kwargs)
    cache._cache = TTLCache(maxsize=8, ttl=60, timer=reloj)
    return cache


# --- La caché -------------------------------------------------------------------------------


async def test_expired_copy_is_returned_at_once_and_refreshed_once_behind():
    reloj, fuente = _Reloj(), _Fuente("vieja", "nueva")
    cache = _cache(reloj)
    assert await cache.get_or_fetch("k", fuente) == "vieja"
    reloj.t += 61

    respuestas = await _sin_esperar(asyncio.gather(*[cache.get_or_fetch("k", fuente) for _ in range(5)]))

    assert respuestas == ["vieja"] * 5
    fuente.abrir.set()
    await cache.flush_refreshes()
    assert fuente.llamadas == 2
    assert await cache.get_or_fetch("k", fuente) == "nueva"
    assert fuente.llamadas == 2


async def test_copy_older_than_the_limit_waits_for_the_source():
    reloj, fuente = _Reloj(), _Fuente("vieja", "nueva")
    cache = _cache(reloj)
    await cache.get_or_fetch("k", fuente)
    reloj.t += 301

    pedido = asyncio.create_task(cache.get_or_fetch("k", fuente))
    await asyncio.sleep(0.01)
    assert not pedido.done()
    fuente.abrir.set()
    assert await pedido == "nueva"


async def test_allow_stale_false_waits_for_the_new_value():
    reloj, fuente = _Reloj(), _Fuente("vieja", "nueva")
    cache = _cache(reloj)
    await cache.get_or_fetch("k", fuente)
    reloj.t += 61
    fuente.abrir.set()

    assert await cache.get_or_fetch("k", fuente, allow_stale=False) == "nueva"


async def test_a_failed_refresh_keeps_the_copy():
    reloj, fuente = _Reloj(), _Fuente("vieja", RuntimeError("caída"))
    cache = _cache(reloj)
    await cache.get_or_fetch("k", fuente)
    reloj.t += 61
    fuente.abrir.set()

    assert await cache.get_or_fetch("k", fuente) == "vieja"
    await cache.flush_refreshes()
    assert await cache.get_or_fetch("k", fuente) == "vieja"


async def test_a_value_built_from_a_stale_copy_is_not_kept_as_fresh():
    reloj, serie = _Reloj(), _Fuente(1, 2)
    hijas, derivada = _cache(reloj), _cache(reloj)

    async def armar():
        return await hijas.get_or_fetch("serie", serie) * 10

    await hijas.get_or_fetch("serie", serie)
    reloj.t += 61
    assert await _sin_esperar(derivada.get_or_fetch("d", armar)) == 10   # armada con la serie vencida
    serie.abrir.set()
    await hijas.flush_refreshes()

    assert await derivada.get_or_fetch("d", armar) == 10                 # no quedó como fresca...
    await derivada.flush_refreshes()
    assert await derivada.get_or_fetch("d", armar) == 20                 # ...y detrás tomó la serie nueva


class _Persistencia:
    ttl_seconds = 1000

    def __init__(self, edad: float) -> None:
        self.edad = edad

    async def load(self, key):
        return Persisted("persistida", self.ttl_seconds - self.edad)

    async def save(self, key, value):
        pass


async def test_after_a_restart_a_recent_persisted_copy_answers_without_waiting():
    fuente = _Fuente("nueva")
    fuente.llamadas = 1                      # desde la primera llamada queda trabada
    cache = _cache(_Reloj(), persistence=_Persistencia(edad=200))

    assert await _sin_esperar(cache.get_or_fetch("k", fuente)) == "persistida"
    fuente.abrir.set()
    await cache.flush_refreshes()
    assert await cache.get_or_fetch("k", fuente) == "nueva"


async def test_after_a_restart_an_old_persisted_copy_is_not_served_first():
    cache = _cache(_Reloj(), persistence=_Persistencia(edad=301))

    async def fuente():
        return "nueva"

    assert await cache.get_or_fetch("k", fuente) == "nueva"


# --- Cada fuente ----------------------------------------------------------------------------


def test_every_source_cache_has_a_maximum_stale_age():
    assert openmeteo._CACHE_CURRENT._swr_ttl == 1800
    assert openmeteo._CACHE_FORECAST._swr_ttl == 10800
    assert openmeteo._CACHE_NOWCAST._swr_ttl == 1800
    assert awc_metar.metar_entries_cache._swr_ttl == 1800
    assert taf._taf_cache._swr_ttl == 10800


class _OpenMeteoTrabado:
    def __init__(self) -> None:
        self.llamadas = 0
        self.abrir = asyncio.Event()

    async def get_json(self, params, failure_message, *log_args):
        self.llamadas += 1
        if self.llamadas > 1:
            await self.abrir.wait()
        return {"current": {"time": "2026-12-30T12:00", "temperature_2m": float(self.llamadas)}}


@pytest.fixture
def open_meteo(monkeypatch):
    reloj, fuente = _Reloj(), _OpenMeteoTrabado()
    cache = openmeteo._CACHE_CURRENT
    monkeypatch.setattr(cache, "_cache", TTLCache(maxsize=256, ttl=600, timer=reloj))
    anterior = om_source.set_source(fuente)
    yield reloj, fuente, cache
    om_source.set_source(anterior)


async def test_open_meteo_current_answers_with_the_expired_copy(open_meteo):
    reloj, fuente, cache = open_meteo
    await openmeteo.get_current(-31.4, -64.2)
    reloj.t += 601

    assert (await _sin_esperar(openmeteo.get_current(-31.4, -64.2))).temp_c == 1.0

    fuente.abrir.set()
    await cache.flush_refreshes()
    assert (await openmeteo.get_current(-31.4, -64.2)).temp_c == 2.0


async def test_alert_forecast_never_takes_the_expired_copy(monkeypatch):
    from app.services.alertas import pronostico

    visto = {}

    async def falso(request, parse, **kwargs):
        visto.update(kwargs)
        return None

    monkeypatch.setattr(pronostico, "fetch_series_or_raise", falso)
    zona = type("Zona", (), {"lat": -31.4, "lon": -64.2})()
    await pronostico.pronostico_de_zona(zona, datetime.now(timezone.utc))
    assert visto["allow_stale"] is False


async def _esperar_refresco_smn():
    await asyncio.wait_for(smn._refresh_task, timeout=2.0)


@pytest.fixture
def smn_leido(monkeypatch):
    """Feed SMN ya leído una vez, con reloj propio y un segundo pedido del índice trabado hasta `abrir`."""
    base = datetime(2026, 10, 6, 15, 0, tzinfo=timezone.utc)
    reloj = _Reloj()
    monkeypatch.setattr(smn, "_monotonic", reloj)
    monkeypatch.setattr(smn, "_utcnow", lambda: base + timedelta(seconds=reloj.t - 1000.0))
    abrir = asyncio.Event()
    pedidos = []

    async def indice(request):
        pedidos.append(request)
        if len(pedidos) > 1:
            await abrir.wait()
        return _feed_response(STORM_SEVERE)

    with respx.mock(assert_all_called=False) as mock:
        mock.get(_FEED_URL).mock(side_effect=indice)
        _doc_route(mock, STORM_SEVERE)
        yield reloj, abrir, pedidos


async def test_smn_alerts_answer_with_the_last_read_while_refreshing(smn_leido):
    reloj, abrir, pedidos = smn_leido
    primera = await smn.get_smn_alertas(*RIO_CUARTO)
    reloj.t += 1801

    segunda = await _sin_esperar(smn.get_smn_alertas(*RIO_CUARTO))

    assert segunda.available and segunda.alertas == primera.alertas
    abrir.set()
    await _esperar_refresco_smn()
    assert len(pedidos) == 2


async def test_smn_expired_alert_is_not_served_from_the_copy(smn_leido):
    reloj, abrir, _ = smn_leido
    primera = await smn.get_smn_alertas(*RIO_CUARTO)
    vence = primera.alertas[0].fecha_hasta
    reloj.t += 1801
    smn_ahora = smn._utcnow
    salto = (vence - smn_ahora()).total_seconds() + 1
    smn._utcnow = lambda: smn_ahora() + timedelta(seconds=salto)   # solo el reloj de pared: la copia sigue en edad
    try:
        segunda = await _sin_esperar(smn.get_smn_alertas(*RIO_CUARTO))
    finally:
        smn._utcnow = smn_ahora
    assert segunda.available and segunda.alertas == []
    abrir.set()
    await _esperar_refresco_smn()


@pytest.mark.parametrize("pedido", ["pagina_con_copia_vieja", "corrida_de_avisos"])
async def test_smn_waits_when_the_copy_is_too_old_or_for_the_alert_run(smn_leido, pedido):
    reloj, abrir, _ = smn_leido
    await smn.get_smn_alertas(*RIO_CUARTO)
    if pedido == "pagina_con_copia_vieja":
        reloj.t += smn._SWR_MAX_AGE_SECONDS + 1
        tarea = asyncio.create_task(smn.get_smn_alertas(*RIO_CUARTO))
    else:
        reloj.t += 1801
        tarea = asyncio.create_task(smn.get_smn_alertas_en_corrida(*RIO_CUARTO))
    await asyncio.sleep(0.05)
    assert not tarea.done()
    abrir.set()
    assert (await tarea).available


async def test_volcanoes_answer_with_the_last_copy_while_the_images_are_downloaded(monkeypatch):
    reloj = _Reloj()
    monkeypatch.setattr(oavv, "_now", reloj)
    abrir = asyncio.Event()
    trabar = False

    async def imagen(request):
        if trabar:
            await abrir.wait()
        return httpx.Response(200, content=_GREEN_PNG)

    with respx.mock as mock:
        mock.get(_ALERT_URL).mock(side_effect=imagen)
        primera = await oavv.get_volcanes()
        reloj.t += 7201
        trabar = True
        assert await _sin_esperar(oavv.get_volcanes()) == primera
        abrir.set()
        await asyncio.wait_for(oavv._refresh_task, timeout=2.0)


@pytest.mark.parametrize("kind", ["metar", "taf"])
async def test_checkwx_answers_with_the_last_copy_while_asking_again(monkeypatch, kind):
    reloj = _Reloj()
    monkeypatch.setattr(checkwx, "_now", reloj)
    checkwx._reset_for_tests()
    monkeypatch.setattr(checkwx, "_counter", MemoryCounter())
    fuente = _Fuente({"data": ["vieja"]}, {"data": ["nueva"]})

    async def pedir(icao, kind_, progress):
        return await fuente()

    monkeypatch.setattr(checkwx, "_do_http_fetch", pedir)
    await checkwx.fetch_metar("SACO", kind)
    reloj.t += 3599 if kind == "metar" else 3 * 3600 - 1   # vencido el TTL, dentro de la edad aceptada

    assert await _sin_esperar(checkwx.fetch_metar("SACO", kind)) == {"data": ["vieja"]}

    fuente.abrir.set()
    await asyncio.gather(*list(checkwx._inflight.values()))
    assert await checkwx.fetch_metar("SACO", kind) == {"data": ["nueva"]}
    checkwx._reset_for_tests()


async def test_an_answer_from_the_copy_counts_as_a_cache_hit_and_the_refresh_does_not_count():
    reloj, fuente = _Reloj(), _Fuente("vieja", "nueva")
    cache = _cache(reloj)
    await cache.get_or_fetch("k", fuente)
    reloj.t += 61
    token = cache_status.start()
    try:
        await _sin_esperar(cache.get_or_fetch("k", fuente))
        fuente.abrir.set()
        await cache.flush_refreshes()
        assert cache_status.status() == "hit"
    finally:
        cache_status.reset(token)
