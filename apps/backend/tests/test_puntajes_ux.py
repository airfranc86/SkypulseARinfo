"""Hallazgos U02, U05 y U06 de AUDITORIA-UX.md: calor, frío y UV en deporte, lluvia posible en ropa y una sola máxima.

Los cortes de calor son los del índice de calor del NWS (weather.gov/safety/heat-index): 32 °C precaución extrema, 39 °C
peligro. El corte de UV es el 8 de la OMS ("evitá estar afuera en las horas del mediodía").
"""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient

from app.services import herramientas
from app.services.calculators import score_hacer_deporte, score_tender_ropa
from app.services.daily_anchor import consensus_temps
from app.services.hourly_slots import three_hour_slots
from app.services.openmeteo import (
    DailyForecastDataExt,
    MultiModelDailyData,
    merge_hourly_ecmwf,
    parse_hourly_forecast,
)
from tests.hourly_fixtures import AR, DAY0, make_hourly, make_uniform_hourly


def _deporte(temp: float, humedad: float = 30.0, viento: float = 10.0, uv: float | None = None):
    return score_hacer_deporte(temp_c=temp, humidity=humedad, precip=0.0, wind_speed_kmh=viento, uv_index=uv)


# --- U02: calor, frío y UV ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("temp", [39.0, 40.0, 42.0, 45.0])
def test_con_calor_peligroso_no_es_apto(temp: float) -> None:
    r = _deporte(temp)
    assert r.label == "No apto" and r.color == "red"
    assert "calor" in r.headline.lower()


@pytest.mark.parametrize("temp", [32.0, 33.0, 38.9])
def test_con_calor_intenso_es_a_lo_sumo_regular(temp: float) -> None:
    assert _deporte(temp).label == "Regular"


def test_mas_calor_nunca_puntua_mas() -> None:
    puntajes = [_deporte(t).score for t in range(20, 46)]
    assert puntajes == sorted(puntajes, reverse=True)


def test_cuenta_la_sensacion_termica_y_no_solo_la_temperatura() -> None:
    """31 °C con 65 % de humedad se sienten como 36 °C: no puede puntuar igual que 31 °C secos."""
    humedo = _deporte(31.0, humedad=65.0)
    assert _deporte(31.0).label == "Bueno"
    assert humedo.label == "Regular"
    assert humedo.feels_like is not None and humedo.feels_like > 34
    assert "Sensación térmica" in humedo.reason


@pytest.mark.parametrize("temp", [-5.0, -12.0])
def test_bajo_cero_es_a_lo_sumo_regular(temp: float) -> None:
    assert _deporte(temp).score <= 49


def test_el_viento_frio_cuenta_como_sensacion() -> None:
    """2 °C con 19 km/h de viento se sienten bajo cero."""
    assert _deporte(2.0, viento=19.0).score <= 49


def test_uv_muy_alto_es_a_lo_sumo_regular_y_lo_explica() -> None:
    r = _deporte(22.0, uv=8.0)
    assert r.label == "Regular"
    assert "UV 8" in r.reason
    assert r.uv_index == 8.0


@pytest.mark.parametrize("uv", [None, 0.0, 7.4])
def test_uv_menor_a_ocho_o_sin_dato_no_resta(uv: float | None) -> None:
    assert _deporte(22.0, uv=uv).score == 100


def test_el_uv_se_redondea_como_se_muestra() -> None:
    """La pantalla dice "UV 8" desde 7,5: el puntaje usa ese mismo entero."""
    assert "UV 8" in _deporte(22.0, uv=7.5).reason and _deporte(22.0, uv=7.5).label == "Regular"
    assert "UV" not in _deporte(22.0, uv=7.4).reason


def test_el_titular_acompana_a_la_etiqueta() -> None:
    """Un "Bueno" no puede decir "Excelentes condiciones"."""
    assert _deporte(22.0).headline == "Excelentes condiciones para salir"
    for temp in (28.0, 33.0, 42.0, -5.0):
        assert "excelentes" not in _deporte(temp).headline.lower()


def test_la_serie_horaria_trae_el_uv_y_la_mezcla_con_ecmwf_lo_conserva() -> None:
    serie = parse_hourly_forecast({"hourly": {"time": ["2026-12-31T12:00", "2026-12-31T13:00"], "uv_index": [8.55, None]}})
    assert serie.uv_indexes == [8.55, None]
    mezclada = merge_hourly_ecmwf(serie, None)
    assert mezclada.uv_indexes == [8.55, None] and mezclada.uv_indexes is not serie.uv_indexes


def test_la_franja_lleva_el_uv_de_su_hora_como_la_temperatura() -> None:
    """Con el máximo de las 3 h, las 18:00 cargaban con el UV de las 16:00 y se desaconsejaba salir al atardecer."""
    franja = next(s for s in three_hour_slots(make_hourly(24, uv_indexes={16: 9.0, 18: 4.0})) if s.hour_label == "18:00")
    assert franja.uv_index == 4.0


def test_la_tira_de_deporte_baja_en_las_horas_de_uv_muy_alto() -> None:
    ahora = datetime(2026, 9, 19, 7, 0, tzinfo=AR).astimezone(timezone.utc)
    serie = make_hourly(48, start=DAY0, uv_indexes={h: 9.2 for h in range(12, 16)})
    puntajes = {h.hour_label: h.score for h in herramientas.hacer_deporte(serie, ahora).hourly[:5]}
    assert puntajes["12:00"] <= 49 and puntajes["15:00"] <= 49
    assert puntajes["09:00"] == 100 and puntajes["18:00"] == 100


# --- U06: lluvia posible al tender --------------------------------------------------------------------------------


def _ropa(prob: float | None, mm: float = 0.0):
    return score_tender_ropa(temp_c=26.0, humidity=45.0, wind_speed_kmh=10.0, precip_mm=mm, precip_prob_pct=prob)


@pytest.mark.parametrize("prob", [30.0, 39.0, 40.0, 69.0])
def test_con_lluvia_posible_avisa_y_no_es_excelente(prob: float) -> None:
    r = _ropa(prob)
    assert r.label == "Bueno"
    assert r.headline == "Se puede tender, pero puede llover"
    assert f"{prob:.0f}%" in r.reason


def test_con_lluvia_probable_recomienda_otro_dia() -> None:
    r = _ropa(70.0)
    assert r.label == "Regular" and r.headline == "Lluvia probable — mejor otro día"


@pytest.mark.parametrize("prob", [None, 0.0, 29.0])
def test_sin_lluvia_posible_sigue_siendo_dia_ideal(prob: float | None) -> None:
    r = _ropa(prob)
    assert r.label == "Excelente" and r.headline == "Día ideal para tender"


@pytest.mark.parametrize("prob", [29.6, 29.9])
def test_el_titular_no_contradice_al_porcentaje_redondeado(prob: float) -> None:
    """La pantalla redondea: un 29,6 % se lee "30 %", y a 30 % se avisa."""
    assert _ropa(prob).headline == "Se puede tender, pero puede llover"


def test_la_humedad_que_impide_secar_sigue_mandando_en_el_titular() -> None:
    r = score_tender_ropa(temp_c=26.0, humidity=85.0, wind_speed_kmh=10.0, precip_mm=0.0, precip_prob_pct=50.0)
    assert r.headline == "Humedad excesiva — ropa no secará"


# --- U05: una sola máxima ------------------------------------------------------------------------------------------


def _modelo(fechas: list[str], maximas: list[float | None], minimas: list[float | None]) -> DailyForecastDataExt:
    vacio: list = [None] * len(fechas)
    campos = {f: vacio for f in DailyForecastDataExt.__dataclass_fields__}
    return DailyForecastDataExt(**{**campos, "dates": fechas, "temp_max": maximas, "temp_min": minimas})


def _consenso(fechas: list[str], gfs: list[float | None], ecmwf: list[float | None]) -> MultiModelDailyData:
    n = len(fechas)
    return MultiModelDailyData(
        models={"gfs_seamless": _modelo(fechas, gfs, [10.0] * n), "ecmwf_ifs025": _modelo(fechas, ecmwf, [13.0] * n)},
        consensus_pct_per_day=[100.0] * n, rain_consensus_per_day=["all_agree_dry"] * n,
    )


def test_la_temperatura_de_consenso_es_la_de_prevision() -> None:
    daily = _consenso(["2026-09-19"], [27.0], [24.0])
    assert consensus_temps(daily, "2026-09-19") == (26, 12)  # 25,5 y 11,5: medios hacia arriba
    assert consensus_temps(daily, "2026-09-25") == (None, None)
    assert consensus_temps(None, "2026-09-19") == (None, None)


def test_lavar_el_auto_muestra_y_puntua_con_la_maxima_de_prevision() -> None:
    serie = make_hourly(120, start=DAY0)  # 20 °C todo el día
    fechas = ["2026-09-19", "2026-09-20"]
    dias = herramientas.lavar_coche_dias(serie, _consenso(fechas, [36.0, 20.0], [36.0, 20.0]))
    assert (dias[0].temp_max_c, dias[0].temp_min_c) == (36.0, 12.0)
    assert dias[0].score == dias[1].score - 30  # más de 35 °C resta 30
    assert dias[2].temp_max_c == 20.0  # un día sin consenso conserva la de la serie


@pytest.mark.integration
async def test_ropa_y_auto_dan_la_misma_maxima_que_prevision(async_client: AsyncClient) -> None:
    serie = make_uniform_hourly(temp_c=24.0)
    fechas = sorted(set(serie.dates))
    daily = _consenso(fechas, [27.0] * len(fechas), [25.0] * len(fechas))
    with (
        patch("app.routers.tools.get_hourly_series", AsyncMock(return_value=serie)),
        patch("app.routers.tools.get_multi_model_daily", AsyncMock(return_value=daily)),
    ):
        ropa = (await async_client.get("/api/tools/tender-ropa/forecast?lat=-34.6&lon=-58.4")).json()
        auto = (await async_client.get("/api/tools/lavar-coche?lat=-34.6&lon=-58.4")).json()
    assert {d["temp_max_c"] for d in ropa["days"]} == {26.0}
    assert {d["temp_max_c"] for d in auto["days"]} == {26.0}


@pytest.mark.integration
@pytest.mark.parametrize("falla", [None, RuntimeError("boom")])
async def test_sin_el_consenso_las_herramientas_responden_igual(async_client: AsyncClient, falla) -> None:
    serie = make_uniform_hourly(temp_c=24.0)
    consenso = AsyncMock(side_effect=falla) if falla else AsyncMock(return_value=None)
    with (
        patch("app.routers.tools.get_hourly_series", AsyncMock(return_value=serie)),
        patch("app.routers.tools.get_multi_model_daily", consenso),
    ):
        r = await async_client.get("/api/tools/tender-ropa/forecast?lat=-34.6&lon=-58.4")
    assert r.status_code == 200 and r.json()["days"][0]["temp_max_c"] == 24.0
