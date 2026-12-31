"""La madrugada (0 a 6 h) no cuenta en deporte, ropa ni auto: nadie sale a correr, a tender ni a lavar el auto a esa hora.

Pedido del dueño (31/12/2026): un domingo decía "Lluvia intensa esperada" por 5,8 mm que caían de noche y temprano.
"""
from __future__ import annotations

from datetime import datetime

import pytest

from app.services import calculators, herramientas
from app.services.madrugada import desde_la_manana, sin_madrugada
from app.services.tools_builder import daily_aggregates
from tests.hourly_fixtures import AR, make_hourly


def _a_las(hora: int, minuto: int = 0) -> datetime:
    return datetime(2026, 9, 19, hora, minuto, tzinfo=AR)


# --- La serie sin madrugada -----------------------------------------------------------------------------------------


def test_la_lluvia_y_la_tormenta_de_la_madrugada_no_cuentan_y_las_del_dia_si() -> None:
    # La lluvia de cada hora es la de los 60 minutos anteriores: la de las 06:00 todavía es de madrugada.
    om = sin_madrugada(make_hourly(24, precipitations={3: 4.0, 6: 2.0, 7: 0.5}, weather_codes={3: 95, 12: 61}, cape_j_kg={3: 3000.0}))
    dia = daily_aggregates(om, days=1)[0]
    assert (dia.precip_sum_mm, dia.weather_code, dia.cape_max_j_kg) == (0.5, 61, 0.0)


def test_el_viento_y_la_humedad_de_la_madrugada_no_entran_en_el_dia() -> None:
    om = sin_madrugada(make_hourly(24, humidities={h: 100.0 for h in range(6)}, wind_speeds={2: 60.0}))
    dia = daily_aggregates(om, days=1)[0]
    assert (dia.humidity_mean, dia.wind_speed_max_kmh) == (50.0, 10.0)


def test_la_serie_original_no_cambia() -> None:
    """Es la misma copia en caché que usan Previsión y Mora: el pronóstico sí muestra la madrugada."""
    om = make_hourly(24, precipitations={3: 4.0})
    sin_madrugada(om)
    assert om.precipitations[3] == 4.0


@pytest.mark.parametrize(("hora", "minuto", "esperada"), [(0, 0, "06:00"), (3, 10, "06:00"), (5, 59, "06:00"), (6, 0, None), (23, 50, None)])
def test_de_madrugada_se_responde_por_las_seis(hora: int, minuto: int, esperada: str | None) -> None:
    ahora, etiqueta = desde_la_manana(_a_las(hora, minuto))
    assert etiqueta == esperada
    assert ahora == (_a_las(6) if esperada else _a_las(hora, minuto))


def test_una_hora_sin_pronostico_sigue_sin_pronostico() -> None:
    assert sin_madrugada(make_hourly(24, precipitations={3: None})).precipitations[3] is None


# --- Auto -----------------------------------------------------------------------------------------------------------


def test_auto_una_lluvia_solo_de_madrugada_no_arruina_el_dia() -> None:
    dia = herramientas.lavar_coche_dias(make_hourly(24, precipitations={2: 6.0, 4: 3.0}, weather_codes={3: 95}))[0]
    assert (dia.label, dia.headline, dia.precip_mm) == ("Excelente", "Ideal para lavar", 0.0)


def test_auto_una_suma_diaria_no_se_llama_lluvia_intensa() -> None:
    """La intensidad se mide por hora (OMM: intensa desde 7,6 mm/h); 5,8 mm en todo un día es poca lluvia."""
    r = calculators.score_lavar_coche(temp_max_c=30, precip_mm=5.8, wind_speed_kmh=12, humidity=60)
    assert r.headline == "Lluvia prevista — mejor otro día"


def test_auto_la_lluvia_de_dia_sigue_contando() -> None:
    assert herramientas.lavar_coche_dias(make_hourly(24, precipitations={15: 6.0}))[0].score <= 40


# --- Deporte --------------------------------------------------------------------------------------------------------


def test_deporte_no_ofrece_ni_puntua_horas_de_madrugada() -> None:
    r = herramientas.hacer_deporte(make_hourly(72), _a_las(20))
    horas = [h.hour_label for h in r.hourly]
    assert horas and not {"00:00", "03:00"} & set(horas)
    assert "06:00" in horas


def test_deporte_a_la_noche_no_se_bloquea_por_lluvia_ni_tormenta_de_la_madrugada() -> None:
    om = make_hourly(72, precipitations={26: 8.0}, weather_codes={26: 95}, cape_j_kg={26: 3000.0})
    r = herramientas.hacer_deporte(om, _a_las(20))
    assert (r.label, r.precip, r.from_hour) == ("Excelente", 0.0, None)


def test_deporte_consultado_de_madrugada_responde_por_las_seis() -> None:
    om = make_hourly(48, temps_c={3: 5.0}, weather_codes={3: 95})
    r = herramientas.hacer_deporte(om, _a_las(3))
    assert (r.from_hour, r.temp, r.label) == ("06:00", 20.0, "Excelente")
    assert r.best_window == "A las 06:00"


def test_deporte_una_tormenta_de_dia_sigue_bloqueando() -> None:
    assert herramientas.hacer_deporte(make_hourly(48, weather_codes={14: 95}), _a_las(9)).label == "No apto"


def test_ropa_casi_a_medianoche_no_pierde_puntos_por_falta_de_pronostico() -> None:
    """A las 23:10 las próximas 6 h son todas de madrugada: no cuentan, pero tampoco son "sin datos"."""
    om = make_hourly(48)
    assert herramientas.tender_ropa(om, _a_las(23, 10)).score == herramientas.tender_ropa(om, _a_las(12)).score


# --- Ropa -----------------------------------------------------------------------------------------------------------


def test_ropa_la_mejor_franja_no_salta_de_una_noche_a_la_manana_siguiente() -> None:
    """Sin las franjas de madrugada, las 21:00 y las 06:00 quedan juntas en la lista, pero no son horas seguidas."""
    r = herramientas.tender_ropa(make_hourly(72, temps_c={h: 25.0 for h in range(72)}, humidities={h: 40.0 for h in range(72)}), _a_las(12))
    assert not {"00:00", "03:00"} & {h.hour_label for h in r.hourly}
    assert r.best_window == "06:00–21:00"


# --- Mora -----------------------------------------------------------------------------------------------------------


def test_mora_aclara_que_de_madrugada_responde_por_las_seis() -> None:
    from app.services.asistente.modelo import _herramienta

    assert _herramienta({"titulo": "Buen momento", "motivo": "Sin lluvia", "vale_para_las": "06:00"}).startswith("Para las 06:00: ")
