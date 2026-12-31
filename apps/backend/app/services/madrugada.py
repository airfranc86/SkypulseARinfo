"""La madrugada (de 0 a 6 h) no cuenta para tender la ropa, hacer deporte ni lavar el auto: nadie lo hace a esa hora.

Solo lo usan las herramientas. Previsión, los avisos y los datos del tiempo de Mora siguen mostrando la madrugada.
Funciones puras: `sin_madrugada` devuelve una copia, porque la serie original está en la caché que comparten todos.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from typing import TypeVar

from app.services.openmeteo import HourlyForecastExt

FIN_MADRUGADA_H = 6
_AR = timezone(timedelta(hours=-3))  # Argentina no tiene horario de verano

_T = TypeVar("_T")


def es_madrugada(hour_label: str) -> bool:
    """Si la hora local "HH:MM" es de madrugada (00:00 a 05:59)."""
    return int(hour_label[:2]) < FIN_MADRUGADA_H


def sin_madrugada(om: HourlyForecastExt) -> HourlyForecastExt:
    """Copia de la serie en la que la madrugada no suma nada.

    Lluvia, probabilidad, ráfaga, tormenta y código del tiempo pasan a 0 ("nada que cuente") y no a None: None es "no hay
    pronóstico" y baja el puntaje. Una hora que ya venía sin dato sigue sin dato. El viento y la humedad sí quedan en
    None, porque se promedian y un 0 falsearía la cuenta.

    La lluvia, su probabilidad, la ráfaga y el código de una hora describen los 60 minutos anteriores: los de las 06:00
    todavía son de madrugada. La temperatura no se toca: la mínima del día es la que muestra Previsión.
    """
    horas = [int(label[:2]) for label in om.hour_labels]

    def tapar(valores: list[_T | None], hasta: int, con: _T | None) -> list[_T | None]:
        return [con if hora < hasta and valor is not None else valor for hora, valor in zip(horas, valores)]

    return replace(
        om,
        precipitations=tapar(om.precipitations, FIN_MADRUGADA_H + 1, 0.0),
        precip_probs=tapar(om.precip_probs, FIN_MADRUGADA_H + 1, 0.0),
        weather_codes=tapar(om.weather_codes, FIN_MADRUGADA_H + 1, 0),
        wind_gusts_kmh=tapar(om.wind_gusts_kmh, FIN_MADRUGADA_H + 1, 0.0),
        cape_j_kg=tapar(om.cape_j_kg, FIN_MADRUGADA_H, 0.0),
        wind_speeds=tapar(om.wind_speeds, FIN_MADRUGADA_H, None),
        wind_dirs_deg=tapar(om.wind_dirs_deg, FIN_MADRUGADA_H, None),
        humidities=tapar(om.humidities, FIN_MADRUGADA_H, None),
    )


def desde_la_manana(now: datetime) -> tuple[datetime, str | None]:
    """El momento por el que responde la herramienta: de madrugada, las 06:00 de ese día (y su etiqueta); si no, `now`."""
    local = now.astimezone(_AR)
    if local.hour >= FIN_MADRUGADA_H:
        return now, None
    return local.replace(hour=FIN_MADRUGADA_H, minute=0, second=0, microsecond=0), f"{FIN_MADRUGADA_H:02d}:00"
