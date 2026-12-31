"""Precarga programada de cachés: refresco anticipado, firma del endpoint y que el dashboard no salga a la red después."""
from __future__ import annotations

import asyncio
import io
from dataclasses import replace
from types import SimpleNamespace

import pytest
import respx
from cachetools import TTLCache
from httpx import AsyncClient, Response
from PIL import Image

import app.services.emsc as emsc
import app.services.oavv as oavv
import app.services.smn_alertas as smn_alertas
import app.services.usgs as usgs
from app.core.cache import SingleFlightCache
from app.core import sampling
from app.core.config import Settings, settings
from app.core.refresco import refrescando
from app.core.rate_limit_pause import openmeteo_pause
from app.services import openmeteo, openmeteo_budget, precarga
from app.services.reportes_aeronauticos import awc_budget
from tests.conftest import OPENMETEO_SAMPLE_PAYLOAD, FakeClock
from tests.qstash_helpers import CLAVE_ACTUAL, CLAVE_SIGUIENTE, URL_EVALUAR, firmar

URL_PRECARGA = "https://skypulse-test.example/api/precarga/ejecutar"
RUTA = "/api/precarga/ejecutar"
CUERPO = b"{}"


@pytest.fixture(autouse=True)
def estado_limpio():
    def _limpiar() -> None:
        oavv._volcanes_cache.clear()
        emsc._event_cache.clear()
        usgs._event_cache.clear()
        smn_alertas.reset_cache()
        precarga.reset_para_tests()
        openmeteo_budget._reset_budget_for_tests()

    _limpiar()
    yield
    _limpiar()


@pytest.fixture
def qstash(monkeypatch):
    monkeypatch.setattr(settings, "qstash_current_signing_key", CLAVE_ACTUAL)
    monkeypatch.setattr(settings, "qstash_next_signing_key", CLAVE_SIGUIENTE)
    monkeypatch.setattr(settings, "precarga_url", URL_PRECARGA)
    monkeypatch.setattr(settings, "precarga_activa", True)


async def _llamar(client: AsyncClient, firma: str | None):
    cabeceras = {} if firma is None else {"Upstash-Signature": firma}
    return await client.post(RUTA, content=CUERPO, headers=cabeceras)


# --- La caché --------------------------------------------------------------

async def test_an_entry_about_to_expire_is_fetched_again_only_inside_a_refresh() -> None:
    clock = FakeClock()
    cache: SingleFlightCache[int] = SingleFlightCache(maxsize=4, ttl=600)
    cache._cache = TTLCache(maxsize=4, ttl=600, timer=clock)
    valores = iter(range(10))

    async def fetch() -> int:
        return next(valores)

    assert await cache.get_or_fetch("k", fetch) == 0
    with refrescando(90):
        assert await cache.get_or_fetch("k", fetch) == 0  # le quedan 600 s: no se pide
    clock.advance(520)
    assert await cache.get_or_fetch("k", fetch) == 0  # una persona: la entrada vigente
    with refrescando(90):
        assert await cache.get_or_fetch("k", fetch) == 1


async def test_people_are_served_the_current_entry_while_it_is_being_refreshed() -> None:
    cache: SingleFlightCache[str] = SingleFlightCache(maxsize=4, ttl=600)
    soltar = asyncio.Event()

    async def vieja() -> str:
        return "vieja"

    async def lenta() -> str:
        await soltar.wait()
        return "nueva"

    await cache.get_or_fetch("k", vieja)
    with refrescando(10_000):
        renovacion = asyncio.create_task(cache.get_or_fetch("k", lenta))
    await asyncio.sleep(0)
    assert await asyncio.wait_for(cache.get_or_fetch("k", lenta), 1) == "vieja"
    soltar.set()
    assert await renovacion == "nueva"


# --- Volcanes --------------------------------------------------------------

def _png(color: tuple[int, int, int]) -> bytes:
    salida = io.BytesIO()
    Image.new("RGB", (200, 100), color).save(salida, format="PNG")
    return salida.getvalue()


async def test_a_partial_volcano_refresh_keeps_the_complete_copy() -> None:
    with respx.mock() as mock:
        ruta = mock.get(url__startswith=oavv._BASE_ALERT_URL).mock(
            return_value=Response(200, content=_png((148, 205, 126)))
        )
        assert (await oavv.get_volcanes()).available
        ruta.mock(return_value=Response(500))
        with refrescando(100_000):
            renovada = await oavv.get_volcanes()
        assert ruta.call_count == 20
    assert renovada.available
    assert (await oavv.get_volcanes()).available


# --- Presupuestos ----------------------------------------------------------

def test_the_job_has_its_own_budget_for_a_cold_start(monkeypatch) -> None:
    monkeypatch.setattr(settings, "precarga_puntos", ";".join(["-31.0,-64.0"] * 10))
    admitidas = sum(openmeteo_budget._budget().try_acquire("job:precarga") is None for _ in range(50))
    assert admitidas == 50
    awc_budget._budget_state = None
    assert sum(awc_budget._budget().try_acquire("job:precarga") is None for _ in range(10)) == 10
    awc_budget._budget_state = None


# --- Configuración ---------------------------------------------------------

def test_default_points_are_three_cities_from_the_frontend_list() -> None:
    assert Settings(_env_file=None).puntos_de_precarga == [
        (-31.4135, -64.181), (-34.6037, -58.3816), (-27.46, -58.9867),
    ]


@pytest.mark.parametrize("valor", ["a,b", "1", "91,0", ";".join(["0,0"] * 11)])
def test_bad_points_stop_the_startup(valor: str) -> None:
    with pytest.raises(ValueError):
        Settings(_env_file=None, precarga_puntos=valor)


# --- El endpoint -----------------------------------------------------------

async def test_it_starts_off(async_client: AsyncClient, qstash, monkeypatch) -> None:
    monkeypatch.setattr(settings, "precarga_activa", False)
    respuesta = await _llamar(async_client, firmar(CUERPO, sub=URL_PRECARGA))
    assert respuesta.status_code == 200
    assert respuesta.json() == {"estado": "apagada"}


@pytest.mark.parametrize(
    "firma",
    [
        lambda: None,
        lambda: "basura",
        lambda: firmar(CUERPO, sub=URL_EVALUAR),  # firmada para las alertas: acá no vale
        lambda: firmar(b"otro", sub=URL_PRECARGA),
        lambda: firmar(CUERPO, sub=URL_PRECARGA, exp_en=-3600),
    ],
)
async def test_without_a_valid_signature_nothing_is_fetched(async_client: AsyncClient, qstash, firma) -> None:
    with respx.mock() as mock:
        respuesta = await _llamar(async_client, firma())
        assert not mock.calls
    assert respuesta.status_code == 401
    assert respuesta.json() == {"detail": "no_autorizado"}


async def test_without_a_configured_url_everything_is_rejected(async_client: AsyncClient, qstash, monkeypatch) -> None:
    monkeypatch.setattr(settings, "precarga_url", "")
    assert (await _llamar(async_client, firmar(CUERPO, sub=URL_PRECARGA))).status_code == 401


# --- De punta a punta ------------------------------------------------------

def _openmeteo(request) -> Response:
    q = request.url.params
    if "current" in q:
        return Response(200, json=OPENMETEO_SAMPLE_PAYLOAD)
    horas = [f"2030-01-01T{h:02d}:00" for h in range(24)]
    bloque = "daily" if "daily" in q else "hourly"
    tiempos = ["2030-01-01"] if bloque == "daily" else horas
    datos = {campo: [1.0] * len(tiempos) for campo in q[bloque].split(",")}
    datos["time"] = tiempos
    if bloque == "daily":
        datos["sunrise"] = ["2030-01-01T06:00"]
        datos["sunset"] = ["2030-01-01T20:00"]
    return Response(200, json={bloque: datos})


@pytest.fixture
def fuentes(monkeypatch):
    with respx.mock(assert_all_called=False) as mock:
        om = mock.get(url__startswith=settings.openmeteo_base_url).mock(side_effect=_openmeteo)
        awc = mock.get(url__startswith="https://aviationweather.gov").mock(return_value=Response(200, json=[]))
        volcanes = mock.get(url__startswith=oavv._BASE_ALERT_URL).mock(
            return_value=Response(200, content=_png((148, 205, 126)))
        )
        smn = mock.get(url__startswith=settings.smn_cap_feed_url).mock(
            return_value=Response(200, content=b'<?xml version="1.0"?><rss version="2.0"><channel></channel></rss>')
        )
        mock.get(url__startswith=emsc._EMSC_URL).mock(return_value=Response(200, text=""))
        mock.get(url__startswith=settings.usgs_base_url).mock(return_value=Response(200, json={"features": []}))
        yield SimpleNamespace(om=om, awc=awc, volcanes=volcanes, smn=smn)


@pytest.mark.live_current_observation
@pytest.mark.live_hourly_ecmwf
async def test_after_a_run_the_users_requests_do_not_go_upstream(
    async_client: AsyncClient, qstash, fuentes, monkeypatch
) -> None:
    monkeypatch.setattr(settings, "precarga_puntos", "-31.4135,-64.181")
    respuesta = await _llamar(async_client, firmar(CUERPO, sub=URL_PRECARGA))
    assert respuesta.status_code == 200
    resumen = respuesta.json()
    assert (resumen["estado"], resumen["puntos"]) == ("completa", 1)
    antes = (fuentes.om.call_count, fuentes.awc.call_count, fuentes.volcanes.call_count, fuentes.smn.call_count)
    assert antes == (5, 1, 10, 1)

    for url in (
        "/api/weather/dashboard?lat=-31.4135&lon=-64.181",
        "/api/volcanes",
        "/api/alertas-smn?lat=-31.4135&lon=-64.181",
    ):
        assert (await async_client.get(url)).status_code == 200, url
    assert (fuentes.om.call_count, fuentes.volcanes.call_count, fuentes.smn.call_count) == (5, 10, 1)

    # La corrida siguiente, con todo vigente, no gasta nada en lo que dura más que un METAR.
    segunda = await _llamar(async_client, firmar(CUERPO, sub=URL_PRECARGA))
    assert segunda.status_code == 200
    assert (fuentes.om.call_count, fuentes.volcanes.call_count, fuentes.smn.call_count) == (5, 10, 1)


async def test_with_open_meteo_paused_the_points_are_deferred(fuentes, monkeypatch) -> None:
    monkeypatch.setattr(settings, "precarga_puntos", "-31.4,-64.2;-34.6,-58.4")
    openmeteo_pause.trip(60)
    resumen = await precarga.precargar()
    assert (resumen["puntos"], resumen["puntos_diferidos"], resumen["estado"]) == (0, 2, "incompleta")
    assert fuentes.om.call_count == 0


@pytest.mark.parametrize(("desde_que_vencio", "sale"), [(0, False), (599, False), (600, True)])
async def test_after_a_429_the_probe_is_left_to_people_for_a_while(
    fuentes, monkeypatch, desde_que_vencio: int, sale: bool
) -> None:
    monkeypatch.setattr(settings, "precarga_puntos", "-31.4,-64.2;-34.6,-58.4")
    reloj = FakeClock()
    monkeypatch.setattr(openmeteo_pause, "clock", reloj)
    openmeteo_pause.trip(120)
    reloj.advance(120 + desde_que_vencio)

    resumen = await precarga.precargar()

    assert resumen["puntos"] == (2 if sale else 0)
    assert bool(fuentes.om.call_count) is sale
    assert fuentes.awc.call_count == 2  # el METAR no depende de Open-Meteo
    if not sale:
        assert openmeteo_pause.allow_request()  # la prueba sigue libre para el pedido de una persona


async def test_two_runs_never_overlap(fuentes) -> None:
    async with precarga._en_curso:
        assert await precarga.precargar() == {"estado": "en_curso"}


async def test_nobody_waits_for_the_smn_refresh_the_job_is_doing(monkeypatch) -> None:
    soltar = asyncio.Event()
    refresco_real = smn_alertas._refresh
    lento = False

    async def refresco(state, passes=1):
        if lento:
            await soltar.wait()
        return await refresco_real(state, passes)

    monkeypatch.setattr(smn_alertas, "_refresh", refresco)
    with respx.mock() as mock:
        mock.get(url__startswith=settings.smn_cap_feed_url).mock(
            return_value=Response(200, content=b'<rss version="2.0"><channel></channel></rss>')
        )
        assert (await smn_alertas.get_smn_alertas()).available
        lento = True
        with refrescando(100_000):
            renovacion = asyncio.create_task(smn_alertas.get_smn_alertas_en_corrida())
        await asyncio.sleep(0.01)
        assert (await asyncio.wait_for(smn_alertas.get_smn_alertas(), 1)).available
        soltar.set()
        await renovacion


def test_the_job_is_not_counted_as_a_user_read() -> None:
    assert sampling.traffic_kind(RUTA) == "job"
    assert sampling.traces_sampler({"asgi_scope": {"path": RUTA}}) == sampling.ALERT_JOB_SAMPLE_RATE


# --- Con stale-while-revalidate puesto: la precarga renueva, no se queda con la copia vencida --------

@pytest.mark.swr
async def test_the_job_waits_for_new_data_where_a_person_gets_the_expired_copy() -> None:
    clock = FakeClock()
    cache: SingleFlightCache[int] = SingleFlightCache(maxsize=4, ttl=600, swr_ttl=10_800)
    cache._cache = TTLCache(maxsize=4, ttl=600, timer=clock)
    valores = iter(range(10))

    async def fetch() -> int:
        return next(valores)

    assert await cache.get_or_fetch("k", fetch) == 0
    clock.advance(700)  # vencida, pero dentro de la ventana de copia vencida
    with refrescando(90):
        assert await cache.get_or_fetch("k", fetch) == 1
    assert await cache.get_or_fetch("k", fetch) == 1  # y quedó guardada como vigente
    await cache.flush_refreshes()
    assert await cache.get_or_fetch("k", fetch) == 1  # no quedó ningún refresco en segundo plano


@pytest.mark.swr
async def test_a_derived_value_is_rebuilt_from_new_series_by_the_job() -> None:
    clock = FakeClock()
    series: SingleFlightCache[int] = SingleFlightCache(maxsize=4, ttl=600, swr_ttl=10_800)
    derivados: SingleFlightCache[int] = SingleFlightCache(maxsize=4, ttl=600, swr_ttl=10_800)
    for cache in (series, derivados):
        cache._cache = TTLCache(maxsize=4, ttl=600, timer=clock)
    valores = iter(range(10))

    async def serie() -> int:
        return next(valores)

    async def derivado() -> int:
        return await series.get_or_fetch("s", serie) * 10

    assert await derivados.get_or_fetch("d", derivado, persist=False) == 0
    clock.advance(700)
    with refrescando(90):
        assert await derivados.get_or_fetch("d", derivado, persist=False) == 10
    assert "d" in derivados._cache


@pytest.mark.swr
async def test_the_job_gets_the_new_volcano_read_not_the_last_one() -> None:
    with respx.mock() as mock:
        ruta = mock.get(url__startswith=oavv._BASE_ALERT_URL)
        ruta.mock(return_value=Response(200, content=_png((148, 205, 126))))
        assert not (await oavv.get_volcanes()).has_active_alert
        oavv._volcanes_cache.clear()  # venció; `_last` sigue ahí
        ruta.mock(return_value=Response(200, content=_png((255, 0, 0))))
        with refrescando(90):
            renovada = await oavv.get_volcanes()
    assert renovada.has_active_alert


@pytest.mark.swr
async def test_the_job_waits_for_a_new_smn_read() -> None:
    with respx.mock() as mock:
        feed = mock.get(url__startswith=settings.smn_cap_feed_url).mock(
            return_value=Response(200, content=b'<rss version="2.0"><channel></channel></rss>')
        )
        assert (await smn_alertas.get_smn_alertas()).available
        smn_alertas._state = replace(smn_alertas._state, next_attempt_at=0.0)  # toca releer
        with refrescando(90):
            assert (await smn_alertas.get_smn_alertas()).available
        assert feed.call_count == 2


@pytest.mark.swr
@pytest.mark.live_current_observation
@pytest.mark.live_hourly_ecmwf
async def test_a_later_run_goes_upstream_again_for_what_expired(fuentes, monkeypatch) -> None:
    monkeypatch.setattr(settings, "precarga_puntos", "-31.4135,-64.181")
    assert (await precarga.precargar())["estado"] == "completa"
    for cache in (openmeteo._CACHE_CURRENT, openmeteo._CACHE_FORECAST, openmeteo._CACHE_NOWCAST):
        cache._cache.clear()  # vence lo vigente; las copias para servir vencido quedan
    oavv._volcanes_cache.clear()
    smn_alertas._state = replace(smn_alertas._state, next_attempt_at=0.0)

    assert (await precarga.precargar())["estado"] == "completa"
    assert (fuentes.om.call_count, fuentes.volcanes.call_count, fuentes.smn.call_count) == (10, 20, 2)
