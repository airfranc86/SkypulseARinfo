"""Lo que hace que menos pedidos esperen: sismos en la precarga, precarga al arrancar, conexiones que se reutilizan
y tope de llamadas simultáneas a Open-Meteo."""
from __future__ import annotations

import asyncio

import pytest
import respx
from httpx import Response

import app.services.emsc as emsc
import app.services.openmeteo_source as source_module
import app.services.usgs as usgs
from app import main
from app.core import http_client
from app.core.config import settings
from app.core.refresco import refrescando
from app.services import precarga
from app.services.openmeteo_source import HttpOpenMeteoSource

SERVICIOS = [(emsc, emsc._EMSC_URL), (usgs, settings.usgs_base_url)]


@pytest.fixture(autouse=True)
def caches_vacias():
    for modulo, _ in SERVICIOS:
        modulo._event_cache.clear()
    yield
    for modulo, _ in SERVICIOS:
        modulo._event_cache.clear()


def _respuesta(modulo) -> Response:
    return Response(200, text="") if modulo is emsc else Response(200, json={"features": []})


@pytest.mark.parametrize(("modulo", "url"), SERVICIOS)
async def test_the_job_renews_quakes_about_to_expire(modulo, url, monkeypatch) -> None:
    with respx.mock() as mock:
        ruta = mock.get(url__startswith=url).mock(return_value=_respuesta(modulo))
        assert await modulo.precargar() is True
        with refrescando(90):
            await modulo.get_recent_earthquakes(-34.6, -58.4)  # recién traído: no se pide
        assert ruta.call_count == 1
        monkeypatch.setitem(modulo._fetched_at, "en", modulo._now() - settings.cache_ttl_earthquakes_seconds + 30)
        await modulo.get_recent_earthquakes(-34.6, -58.4)  # una persona: la copia vigente
        assert ruta.call_count == 1
        assert await modulo.precargar() is True
        assert ruta.call_count == 2


@pytest.mark.parametrize(("modulo", "url"), SERVICIOS)
async def test_people_do_not_wait_while_the_job_renews_quakes(modulo, url) -> None:
    with respx.mock() as mock:
        mock.get(url__startswith=url).mock(return_value=_respuesta(modulo))
        await modulo.precargar()
        async with modulo._cache_lock:  # el job lo tiene tomado mientras pide
            await asyncio.wait_for(modulo.get_recent_earthquakes(-34.6, -58.4), timeout=1)


@pytest.mark.parametrize(("modulo", "url"), SERVICIOS)
async def test_a_failed_renewal_is_reported_and_keeps_the_copy(modulo, url, monkeypatch) -> None:
    with respx.mock() as mock:
        ruta = mock.get(url__startswith=url).mock(return_value=_respuesta(modulo))
        await modulo.precargar()
        monkeypatch.setitem(modulo._fetched_at, "en", modulo._now() - settings.cache_ttl_earthquakes_seconds + 30)
        ruta.mock(return_value=Response(503))
        assert await modulo.precargar() is False
        assert modulo._event_cache


async def test_the_startup_run_takes_the_saved_copy_instead_of_forcing_a_fetch(monkeypatch) -> None:
    horizontes = []

    async def punto(lat, lon):
        horizontes.append(precarga.horizonte_de_refresco())
        return True

    async def nada(*_args):
        return False

    monkeypatch.setattr(precarga, "_precargar_punto", punto)
    monkeypatch.setattr(precarga, "_disponible", nada)
    monkeypatch.setattr(precarga, "_precargar_sismos", nada)
    monkeypatch.setattr(settings, "precarga_puntos", "-31.4,-64.2")
    precarga.reset_para_tests()

    await precarga.precargar(horizonte=None)
    await precarga.precargar()

    assert horizontes == [None, precarga.HORIZONTE_SEGUNDOS]


@pytest.mark.parametrize("activa", [True, False])
async def test_the_startup_run_follows_the_warmup_switch(monkeypatch, activa) -> None:
    corridas = []

    async def precargar(**kwargs):
        corridas.append(kwargs)
        return {}

    monkeypatch.setattr(precarga, "precargar", precargar)
    monkeypatch.setattr(settings, "precarga_activa", activa)
    async with main.lifespan(main.app):
        await asyncio.sleep(0.01)
    assert corridas == ([{"horizonte": None}] if activa else [])


async def test_idle_connections_are_kept_for_two_minutes() -> None:
    await http_client.create_client()
    try:
        assert http_client.get_client()._transport._pool._keepalive_expiry == 120
    finally:
        await http_client.close_client()


async def test_open_meteo_never_gets_more_calls_at_once_than_the_limit(monkeypatch) -> None:
    monkeypatch.setattr(settings, "openmeteo_max_concurrent", 2)
    en_curso = 0
    maximo = 0

    async def lenta(request):
        nonlocal en_curso, maximo
        en_curso += 1
        maximo = max(maximo, en_curso)
        await asyncio.sleep(0.01)
        en_curso -= 1
        return Response(200, json={})

    await http_client.create_client()
    try:
        with respx.mock() as mock:
            ruta = mock.get(url__startswith=settings.openmeteo_base_url).mock(side_effect=lenta)
            fuente = HttpOpenMeteoSource()
            await asyncio.gather(*(fuente.get_json({"latitude": i}, "falló: %s") for i in range(6)))
        assert (ruta.call_count, maximo) == (6, 2)
    finally:
        await http_client.close_client()


async def test_a_call_waiting_for_its_turn_does_not_go_out_after_a_429(monkeypatch) -> None:
    monkeypatch.setattr(settings, "openmeteo_max_concurrent", 1)

    async def rechaza(request):
        await asyncio.sleep(0.01)
        return Response(429, json={"reason": "Too many concurrent requests"})

    await http_client.create_client()
    try:
        with respx.mock() as mock:
            ruta = mock.get(url__startswith=settings.openmeteo_base_url).mock(side_effect=rechaza)
            fuente = HttpOpenMeteoSource()
            await asyncio.gather(*(fuente.get_json({"latitude": i}, "falló: %s") for i in range(4)))
        assert ruta.call_count == 1
    finally:
        await http_client.close_client()
        source_module.openmeteo_pause.reset()
