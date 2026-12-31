"""Calculadores meteorológicos puros — sin I/O externo."""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

from app.schemas.tools import ToolResult


# ---------------------------------------------------------------------------
# Helpers internos
# ---------------------------------------------------------------------------

ScoreLabel = Literal["Excelente", "Bueno", "Regular", "No apto"]
ScoreColor = Literal["green", "yellow", "red"]


def _label_and_color(score: int) -> tuple[ScoreLabel, ScoreColor]:
    if score >= 75:
        return "Excelente", "green"
    if score >= 50:
        return "Bueno", "yellow"
    if score >= 30:
        return "Regular", "red"
    return "No apto", "red"


# Códigos WMO de tormenta/granizo (Open-Meteo): 95=tormenta, 96/99=tormenta con
# granizo. Ver app/utils/wmo_codes.py — el resto del sitio ya usa esta misma
# clasificación para mostrar el ícono de tormenta.
_STORM_WMO_CODES = {95, 96, 99}

# CAPE (J/kg) — indicador de riesgo convectivo que complementa al código WMO (el CAPE puede anticipar
# tormentas que el weather_code todavía no marca). A partir de ~1000 J/kg el
# potencial de tormenta moderada-severa (incl. granizo) ya es real. Fuente:
# umbrales NOAA SPC (spc.noaa.gov/misc/tables/capetext.htm) — corte "marginal
# → moderadamente inestable". Recalibrado FRA-191 (2026-09-30): este mismo
# corte de 1000 J/kg coincide con el umbral propio de Elkins & Hence 2024
# (J. Applied Meteorology, estudio de radar específico de la región de
# Córdoba) para separar tormentas de granizo dominadas por cizalladura vs.
# dominadas por CAPE — es la evidencia regional más directa que hay a favor
# de mantenerlo, así que no se toca.
_CAPE_STORM_THRESHOLD_J_KG = 1000.0
# Desde 2026-12-15 el veto de las herramientas (_has_storm_risk) ya no usa el CAPE
# solo: daba tormentas falsas en tardes de verano. El corte queda documentado acá.

# Condiciones favorables para granizo (dashboard de Previsión, un solo nivel). Es una INFERENCIA
# propia, no un estándar validado: el corte de CAPE de 1000 J/kg sale de Elkins y Hence 2024
# (J. Applied Meteorology, radar de la región de Córdoba, régimen dominado por CAPE vs. cizalladura).
# El CAPE solo da falsos negativos (hay granizo grande en Córdoba con pocos cientos de J/kg), y por eso
# se exige además un código WMO de tormenta (95..99) en la MISMA hora. No reutiliza el corte de 2500
# J/kg del aviso de tormenta (otra regla) y el push no depende de este indicador.
CAPE_GRANIZO_J_KG = 1000.0
GRANIZO_WMO_MIN = 95
GRANIZO_WMO_MAX = 99

ConvectiveRisk = Literal["low", "moderate", "high", "severe"]


def is_storm_wmo_code(code: int | None) -> bool:
    return code is not None and code in _STORM_WMO_CODES


def is_hail_favorable_hour(cape_j_kg: float | None, weather_code: int | None) -> bool | None:
    """Una hora es favorable a granizo con CAPE >= 1000 J/kg y código WMO 95..99 a la vez.

    None si falta el CAPE o el código: sin dato no se afirma ni se descarta.
    """
    if cape_j_kg is None or weather_code is None:
        return None
    return cape_j_kg >= CAPE_GRANIZO_J_KG and GRANIZO_WMO_MIN <= weather_code <= GRANIZO_WMO_MAX


def compute_convective_risk(cape_j_kg: float | None) -> ConvectiveRisk:
    """
    Clasifica el riesgo convectivo usando SOLO CAPE (J/kg) — sin CIN.

    CIN no está disponible hoy en ninguna fuente consistente con CAPE: el
    dashboard toma el CAPE de Open-Meteo (best_match) y pedirle también la CIN
    mezclaría dos variables de modelos con horas de corrida distintas para un
    mismo par CAPE/CIN — metodológicamente inválido. Queda pendiente para cuando
    se migre a WRF-SMN (FRA-122 fase D), de donde saldrían ambas del mismo modelo.

    Recalibrado FRA-191 (2026-09-30), sin datos propios de eventos (la
    temporada 2026-27 recién arranca, no hay registro local todavía) — con
    literatura meteorológica en su lugar. El umbral "high" volvió al 2500
    J/kg global de NOAA SPC (corte "moderadamente inestable → muy inestable",
    spc.noaa.gov/misc/tables/capetext.htm); antes estaba en 3000 J/kg porque
    se asumía que la orografía de las Sierras de Córdoba necesita más CAPE
    para disparar súper-células. Esa razón no tiene respaldo: Piscitelli
    et al. 2022 (Atmospheric Research 277, radar de 9 años centro-este de
    Argentina) encuentra que las supercélulas de esta región se forman con
    MENOS CAPE que en las Great Plains de EE.UU., no más — y Bruick et al.
    2019 (Monthly Weather Review 147) describe la convección acá como
    forzada por el terreno, no frenada por él. Ningún estudio de la región
    encontrado respalda subir el corte por orografía.

    Caveat real, no resuelto por este recalibrado: la propia SPC no usa CAPE
    solo para pronosticar granizo severo — su índice operativo (SHIP)
    combina CAPE con humedad, lapse rate, cizalladura y temperatura media.
    Sin CIN ni cizalladura (ver arriba), este veto es más propenso a falsos
    positivos que un índice multivariable — limitación conocida, no
    específica de esta región.
    """
    if cape_j_kg is None or cape_j_kg < 1000:
        return "low"
    if cape_j_kg < 2500:
        return "moderate"
    if cape_j_kg < 4500:
        return "high"
    return "severe"


def _has_storm_risk(weather_code: int | None, cape_j_kg: float | None) -> bool:
    """
    Veto de tormenta de las 3 herramientas (tender ropa, lavar el auto, deporte).

    Solo veta cuando el modelo pronostica tormenta (código WMO 95/96/99). El
    CAPE solo ya no alcanza: en verano pasa de 1000 J/kg casi todas las tardes
    y marcaba "Tormenta eléctrica" en días sin tormenta en ningún modelo (caso
    real Córdoba 15/12/2026: miércoles con 6 % de probabilidad de lluvia y sin
    códigos de tormenta). El parámetro cape_j_kg se mantiene para no cambiar
    la firma de los llamadores; el aviso push de tormenta tiene su propia regla
    (app/services/alertas) y no depende de esta función.
    """
    del cape_j_kg  # sin uso a propósito, ver docstring
    return is_storm_wmo_code(weather_code)


# ---------------------------------------------------------------------------
# Sensación térmica
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class FeelsLikeResult:
    formula: Literal["heat_index", "wind_chill", "none"]
    feels_like_c: float
    temp_c: float
    humidity: float | None
    wind_speed_kmh: float | None


def compute_sensacion_termica(
    temp_c: float,
    humidity: float | None,
    wind_speed_kmh: float | None,
) -> FeelsLikeResult:
    """
    Calcula la sensación térmica usando Heat Index (calor) o Wind Chill (frío).
    Condición Heat Index: temp > 26 AND humidity > 40.
    Condición Wind Chill: temp < 10 AND wind > 5.
    Si ninguna aplica, retorna la temperatura real.
    """
    if temp_c > 26 and humidity is not None and humidity > 40:
        T = temp_c * 9 / 5 + 32
        R = humidity
        hi_f = (
            -42.379
            + 2.04901523 * T
            + 10.14333127 * R
            - 0.22475541 * T * R
            - 0.00683783 * T * T
            - 0.05481717 * R * R
            + 0.00122874 * T * T * R
            + 0.00085282 * T * R * R
            - 0.00000199 * T * T * R * R
        )
        feels_like_c = (hi_f - 32) * 5 / 9
        return FeelsLikeResult(
            formula="heat_index",
            feels_like_c=round(feels_like_c, 1),
            temp_c=temp_c,
            humidity=humidity,
            wind_speed_kmh=wind_speed_kmh,
        )

    if temp_c < 10 and wind_speed_kmh is not None and wind_speed_kmh > 5:
        v = wind_speed_kmh
        wc = (
            13.12
            + 0.6215 * temp_c
            - 11.37 * (v ** 0.16)
            + 0.3965 * temp_c * (v ** 0.16)
        )
        return FeelsLikeResult(
            formula="wind_chill",
            feels_like_c=round(wc, 1),
            temp_c=temp_c,
            humidity=humidity,
            wind_speed_kmh=wind_speed_kmh,
        )

    return FeelsLikeResult(
        formula="none",
        feels_like_c=temp_c,
        temp_c=temp_c,
        humidity=humidity,
        wind_speed_kmh=wind_speed_kmh,
    )


# ---------------------------------------------------------------------------
# Cota de nieve
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SnowLevelResult:
    alcaide_m: float
    gradiente_m: float
    m850_hpa_m: float | None
    average_m: float
    temp_c: float
    station_altitude_m: float


def compute_cota_de_nieve(
    temp_c: float,
    station_altitude_m: float,
    temp_850_hpa: float | None,
) -> SnowLevelResult:
    """
    Estima la cota de nieve usando tres métodos:
    1. Alcaide: fórmula empírica española.
    2. Gradiente: lapse rate estándar 6.5 °C/km.
    3. 850 hPa: desde el nivel de presión estándar (~1500 m).
    Los valores negativos se clampean a 0.
    """
    alcaide_raw = 150.0 * (temp_c - 0.5) + station_altitude_m
    alcaide_m = max(0.0, alcaide_raw)

    gradiente_raw = station_altitude_m + (temp_c / 6.5) * 1000.0
    gradiente_m = max(0.0, gradiente_raw)

    m850_hpa_m: float | None = None
    if temp_850_hpa is not None:
        m850_raw = 1500.0 + (temp_850_hpa / 6.5) * 1000.0
        m850_hpa_m = max(0.0, m850_raw)

    values = [v for v in [alcaide_m, gradiente_m, m850_hpa_m] if v is not None]
    average_m = sum(values) / len(values)

    return SnowLevelResult(
        alcaide_m=round(alcaide_m, 2),
        gradiente_m=round(gradiente_m, 2),
        m850_hpa_m=round(m850_hpa_m, 2) if m850_hpa_m is not None else None,
        average_m=round(average_m, 2),
        temp_c=temp_c,
        station_altitude_m=station_altitude_m,
    )


# ---------------------------------------------------------------------------
# TenderRopa
# ---------------------------------------------------------------------------

# Wind direction multipliers: dry/southerly winds favor drying
_WIND_DIR_MULTIPLIER: dict[str, float] = {
    "S": 1.0, "SE": 1.0, "SSE": 1.0, "SSO": 1.0,
    "N": 0.85, "NE": 0.85, "NNE": 0.85, "E": 0.85, "ENE": 0.85, "ESE": 0.85,
    "O": 0.70, "NO": 0.70, "ONO": 0.70, "OSO": 0.70,
    "NNO": 0.75,
}


# Probabilidad de lluvia (%) desde la que tender deja de ser "ideal" y desde la que conviene otro día (criterio propio).
LAUNDRY_RAIN_POSSIBLE_PCT = 30
LAUNDRY_RAIN_LIKELY_PCT = 70


def score_tender_ropa(
    temp_c: float | None,
    humidity: float | None,
    wind_speed_kmh: float | None,
    precip_mm: float | None = None,
    wind_dir_cardinal: str | None = None,
    precip_prob_pct: float | None = None,
    dew_point_c: float | None = None,
    # Legacy alias: used when precip_mm is not provided
    precip_next_6h: float | None = None,
    weather_code: int | None = None,
    cape_j_kg: float | None = None,
) -> ToolResult:
    """
    Calcula la aptitud para tender ropa al aire libre.
    Fórmula continua con bonus por punto de rocío; máximo efectivo 105 → clampeado a 100.

    Pesos:
      Humedad      35 pts
      Temperatura  20 pts
      Viento       25 pts (× multiplicador por dirección)
      Precipitación 20 pts
      Rocío bonus    5 pts

    Veto duro: tormenta o riesgo de granizo → "No apto" directo (además del
    veto ya existente por lluvia significativa + alta probabilidad).
    """
    # Normalise legacy param
    if precip_mm is None:
        precip_mm = precip_next_6h

    if _has_storm_risk(weather_code, cape_j_kg):
        return ToolResult(
            tool="tender-ropa",
            score=5,
            label="No apto",
            color="red",
            headline="Tormenta eléctrica — no tiendas ropa afuera",
            reason="Tormenta eléctrica en el pronóstico.",
            temp=temp_c,
            humidity=humidity,
            wind_speed=wind_speed_kmh,
            precip=precip_mm,
        )

    # ------------------------------------------------------------------
    # A) Humedad (35 pts) — curva continua; >65 % penaliza con veto duro
    # ------------------------------------------------------------------
    if humidity is None:
        hum_score = 17.5
    elif humidity <= 50:
        hum_score = 35.0
    elif humidity <= 65:
        hum_score = 35.0 * (65.0 - humidity) / 15.0
    else:  # >65 %: evaporación cae drásticamente
        hum_score = 0.0

    # ------------------------------------------------------------------
    # B) Temperatura (20 pts) — umbral 12 °C
    # ------------------------------------------------------------------
    if temp_c is None:
        temp_score = 10.0
    elif temp_c >= 20:
        temp_score = 20.0
    elif temp_c >= 12:
        temp_score = 20.0 * (temp_c - 12.0) / 8.0
    elif temp_c >= 5:
        temp_score = 5.0
    else:
        temp_score = 0.0

    # ------------------------------------------------------------------
    # C) Viento (25 pts) — velocidad + dirección
    # ------------------------------------------------------------------
    if wind_speed_kmh is None:
        wind_score = 12.5
    elif 5 <= wind_speed_kmh <= 20:
        wind_score = 25.0
    elif wind_speed_kmh < 5:
        wind_score = 10.0
    elif wind_speed_kmh <= 35:
        wind_score = 25.0 - 20.0 * (wind_speed_kmh - 20.0) / 15.0
    else:
        wind_score = 0.0

    if wind_speed_kmh is not None and wind_speed_kmh > 3:
        dir_upper = (wind_dir_cardinal or "").strip().upper()
        mult = _WIND_DIR_MULTIPLIER.get(dir_upper, 0.90)
        wind_score *= mult

    # ------------------------------------------------------------------
    # D) Precipitación (20 pts) — umbral combinado
    # ------------------------------------------------------------------
    high_prob = precip_prob_pct is not None and precip_prob_pct >= 70

    if precip_mm is not None and precip_mm > 1.0 and high_prob:
        # No apto directo — forzar score bajo antes de bonus
        raw_score = 5.0
        score = max(0, min(100, round(raw_score)))
        label, color = _label_and_color(score)
        return ToolResult(
            tool="tender-ropa",
            score=score,
            label=label,
            color=color,
            headline="No apto para tender ropa",
            reason="Lluvia significativa con alta probabilidad.",
            temp=temp_c,
            humidity=humidity,
            wind_speed=wind_speed_kmh,
            precip=precip_mm,
        )

    if precip_mm is not None and precip_mm > 1.0:
        precip_score = 5.0
    elif precip_mm is not None and precip_mm > 0:
        precip_score = 10.0 if high_prob else 15.0
    elif precip_mm == 0:
        precip_score = 20.0
    else:
        precip_score = 10.0  # sin datos

    # ------------------------------------------------------------------
    # E) Punto de rocío — bonus (5 pts)
    # ------------------------------------------------------------------
    if dew_point_c is None and temp_c is not None and humidity is not None and humidity > 0:
        dew_point_c = temp_c - (100.0 - humidity) / 5.0

    if dew_point_c is not None and temp_c is not None:
        spread = temp_c - dew_point_c
        if spread > 15:
            bonus = 5.0
        elif spread > 10:
            bonus = 3.0
        else:
            bonus = 0.0
    else:
        bonus = 0.0

    raw_score = hum_score + temp_score + wind_score + precip_score + bonus
    score = max(0, min(100, round(raw_score)))

    # Veto por humedad: a >70 % la evaporación es tan baja que la ropa no seca
    # sin importar temperatura o viento.
    if humidity is not None:
        if humidity >= 80:
            score = min(score, 25)
        elif humidity >= 70:
            score = min(score, 44)

    # Veto: lluvia real en curso, aunque no llegue al umbral de "No apto" de
    # arriba (>1mm + alta probabilidad), tampoco debería poder salir
    # "Excelente" — el descuento continuo de precip_score no lo garantiza si
    # humedad/temperatura/viento son ideales.
    if precip_mm is not None and precip_mm > 0:
        score = min(score, 74)

    # Lluvia posible aunque el modelo no dé milímetros: se compara el porcentaje entero que ve la persona.
    prob_shown = math.floor(precip_prob_pct + 0.5) if precip_prob_pct is not None else 0
    rain_possible = prob_shown >= LAUNDRY_RAIN_POSSIBLE_PCT
    rain_likely = prob_shown >= LAUNDRY_RAIN_LIKELY_PCT
    if rain_possible:
        score = min(score, 74)
    if rain_likely:
        score = min(score, 49)

    label, color = _label_and_color(score)

    if humidity is not None and humidity >= 80:
        headline = "Humedad excesiva — ropa no secará"
    elif humidity is not None and humidity >= 70:
        headline = "Humedad alta — secado muy lento"
    elif rain_likely:
        headline = "Lluvia probable — mejor otro día"
    elif rain_possible and score >= 50:
        headline = "Se puede tender, pero puede llover"
    elif score >= 75:
        headline = "Día ideal para tender"
    elif score >= 50:
        headline = "Buenas condiciones para tender"
    elif score >= 30:
        headline = "No es el mejor momento"
    else:
        headline = "No apto para tender ropa"

    factors: list[str] = []
    if humidity is not None and humidity <= 65:
        factors.append(f"humedad {humidity:.0f}%")
    if temp_c is not None and temp_c >= 12:
        factors.append(f"{temp_c:.0f}°C")
    if wind_speed_kmh is not None and wind_speed_kmh <= 20:
        dir_str = f" del {wind_dir_cardinal}" if wind_dir_cardinal else ""
        factors.append(f"viento {wind_speed_kmh:.0f} km/h{dir_str}")
    if precip_mm == 0:
        factors.append("sin lluvia")

    if humidity is not None and humidity >= 70:
        reason = f"Humedad {humidity:.0f}% — la ropa no seca bien por encima del 70%."
        if factors:
            reason += f" Factores favorables: {', '.join(factors)}."
    elif factors:
        reason = f"Factores favorables: {', '.join(factors)}."
    else:
        reason = "Condiciones desfavorables."
    if rain_possible:
        reason = f"Probabilidad de lluvia: {prob_shown}%. {reason}"

    return ToolResult(
        tool="tender-ropa",
        score=score,
        label=label,
        color=color,
        headline=headline,
        reason=reason,
        temp=temp_c,
        humidity=humidity,
        wind_speed=wind_speed_kmh,
        precip=precip_mm,
    )


# ---------------------------------------------------------------------------
# HacerDeporte
# ---------------------------------------------------------------------------

def _format_decimal(value: float) -> str:
    """Una cifra decimal con coma ("25,3")."""
    return f"{value:.1f}".replace(".", ",")


def _format_mm(mm: float) -> str:
    """Milímetros en castellano rioplatense: "2 mm", "0,5 mm"; lo que redondea a cero no se muestra como "0 mm"."""
    rounded = round(mm, 1)
    if rounded == 0:
        return "menos de 0,1 mm"
    text = f"{rounded:.1f}".removesuffix(".0").replace(".", ",")
    return f"{text} mm"


# Techos de deporte por sensación térmica: categorías del índice de calor del NWS (weather.gov/safety/heat-index).
# 90 °F ("extreme caution"): golpe de calor posible con actividad física. 103 °F ("danger"): agotamiento probable.
SPORT_HEAT_CAUTION_C = 32.0
SPORT_HEAT_DANGER_C = 39.0
# Bajo cero de sensación la página ya avisa riesgo de hipotermia: el puntaje la acompaña (criterio propio).
SPORT_COLD_CAUTION_C = 0.0
# Desde 8 la OMS recomienda no estar afuera en las horas del mediodía (who.int, "The ultraviolet (UV) index").
SPORT_UV_AVOID = 8


def score_hacer_deporte(
    temp_c: float | None,
    humidity: float | None,
    precip: float | None,
    wind_speed_kmh: float | None,
    weather_code: int | None = None,
    cape_j_kg: float | None = None,
    uv_index: float | None = None,
) -> ToolResult:
    """
    Calcula la aptitud para hacer deporte al aire libre.
    Temperatura ideal: 10-25 °C. Sin lluvia. Humedad baja. Viento moderado.
    Techos por salud: sensación de 39 °C o más → "No apto"; de 32 °C o más, bajo cero o UV de 8 o más → "Regular".
    Veto duro: tormenta o riesgo de granizo detectado → "No apto" directo,
    sin importar qué tan buenos sean el resto de los factores.
    """
    feels_like = (
        compute_sensacion_termica(temp_c, humidity, wind_speed_kmh).feels_like_c if temp_c is not None else None
    )

    if _has_storm_risk(weather_code, cape_j_kg):
        return ToolResult(
            tool="hacer-deporte",
            score=5,
            label="No apto",
            color="red",
            headline="Tormenta eléctrica — no hagas deporte al aire libre",
            reason="Tormenta eléctrica en el pronóstico.",
            temp=temp_c,
            humidity=humidity,
            wind_speed=wind_speed_kmh,
            precip=precip,
            feels_like=feels_like,
            uv_index=uv_index,
        )

    score = 0
    factors: list[str] = []
    # Lo que resta puntos, con el dato que lo causa: sin esto el motivo de un
    # "Regular" listaba solo lo bueno. Un dato faltante no es una penalización.
    penalties: list[str] = []

    if temp_c is not None and 10 <= temp_c <= 25:
        score += 30
        factors.append("temperatura óptima")
    elif temp_c is not None and temp_c > 25:
        # Una cifra decimal; nunca redondea hacia adentro del rango (25,04 no puede leerse "25,0 por encima").
        penalties.append(f"Calor: {_format_decimal(max(round(temp_c, 1), 25.1))} °C, por encima del rango ideal")
    elif temp_c is not None:
        penalties.append(f"Frío: {_format_decimal(min(round(temp_c, 1), 9.9))} °C, por debajo del rango ideal")

    extreme_heat = feels_like is not None and feels_like >= SPORT_HEAT_CAUTION_C
    freezing = feels_like is not None and feels_like < SPORT_COLD_CAUTION_C
    if (extreme_heat or freezing) and round(feels_like) != round(temp_c):
        penalties.append(f"Sensación térmica de {round(feels_like)} °C")

    # El índice UV se informa como entero: el puntaje usa el mismo número que muestra la pantalla.
    uv_shown = math.floor(uv_index + 0.5) if uv_index is not None else None
    high_uv = uv_shown is not None and uv_shown >= SPORT_UV_AVOID
    if high_uv:
        penalties.append(f"UV {uv_shown}, muy alto: mejor temprano o al atardecer")

    if humidity is not None and humidity < 70:
        score += 25
        factors.append("humedad tolerable")
    elif humidity is not None:
        penalties.append(f"Humedad de {round(humidity)}%")

    if precip is not None and precip == 0:
        score += 25
        factors.append("sin lluvia")
    elif precip is not None and precip > 0:
        # `precip` es el acumulado de las próximas 12 h (_SPORT_OUTLOOK_HOURS en services/herramientas.py).
        penalties.append(f"Lluvia prevista: {_format_mm(precip)} en 12 h")

    if wind_speed_kmh is not None and wind_speed_kmh < 20:
        score += 20
        factors.append("viento suave")
    elif wind_speed_kmh is not None:
        penalties.append(f"Viento de {round(wind_speed_kmh)} km/h")

    # Veto: el bloque de arriba solo le resta el bonus de "sin lluvia" (25 pts)
    # a la lluvia — con el resto de los factores ideales eso deja el score
    # justo en el límite de "Excelente" aunque esté lloviendo. Mismo patrón de
    # techo ya usado en score_lavar_coche/score_tender_ropa: cualquier lluvia
    # real quita el "Excelente"; lluvia moderada o más quita también el "Bueno".
    if precip is not None and precip > 0:
        score = min(score, 74)
    if precip is not None and precip > 1:
        score = min(score, 49)

    # Techos por salud: sumar puntos por "sin lluvia" y "viento suave" no compensa un calor peligroso.
    dangerous_heat = feels_like is not None and feels_like >= SPORT_HEAT_DANGER_C
    if extreme_heat or freezing or high_uv:
        score = min(score, 49)
    if dangerous_heat:
        score = min(score, 20)

    label, color = _label_and_color(score)

    if dangerous_heat:
        headline = "Calor peligroso — no hagas deporte ahora"
    elif label == "Excelente":
        headline = "Excelentes condiciones para salir"
    elif label == "Bueno":
        headline = "Buenas condiciones, con algún cuidado"
    elif label == "Regular":
        headline = "Condiciones regulares, tomá precauciones"
    else:
        headline = "No es recomendable hacer deporte ahora"

    sentences = [f"{penalty}." for penalty in penalties]
    if factors:
        sentences.append(f"Factores favorables: {', '.join(factors)}.")
    reason = " ".join(sentences) if sentences else "Condiciones desfavorables para deporte."

    return ToolResult(
        tool="hacer-deporte",
        score=score,
        label=label,
        color=color,
        headline=headline,
        reason=reason,
        temp=temp_c,
        humidity=humidity,
        wind_speed=wind_speed_kmh,
        precip=precip,
        feels_like=feels_like,
        uv_index=uv_index,
    )


# ---------------------------------------------------------------------------
# LavarCoche
# ---------------------------------------------------------------------------

def score_lavar_coche(
    temp_max_c: float | None,
    precip_mm: float | None,
    wind_speed_kmh: float | None,
    humidity: float | None,
    weather_code: int | None = None,
    cape_j_kg: float | None = None,
) -> ToolResult:
    """
    Calcula la aptitud para lavar el coche al aire libre (pronóstico diario).
    La precipitación es el factor más determinante.
    Veto duro: tormenta o riesgo de granizo → "No apto" directo (el granizo
    puede dañar la pintura, no es solo "se va a mojar de nuevo").
    """
    if _has_storm_risk(weather_code, cape_j_kg):
        return ToolResult(
            tool="lavar-coche",
            score=5,
            label="No apto",
            color="red",
            headline="Tormenta eléctrica — no laves el auto hoy",
            reason="Tormenta eléctrica en el pronóstico.",
            temp=temp_max_c,
            humidity=humidity,
            wind_speed=wind_speed_kmh,
            precip=precip_mm,
        )

    score = 100

    # Precipitación — factor más importante
    p = precip_mm or 0.0
    if p > 5:
        score = max(0, score - 60)
    elif p > 1:
        score = max(0, score - 35)
    elif p > 0:
        score = max(0, score - 15)

    # Temperatura (5–30 °C ideal)
    t = temp_max_c
    if t is None or t < 5 or t > 35:
        score = max(0, score - 30)
    elif t < 10 or t > 30:
        score = max(0, score - 15)

    # Viento
    w = wind_speed_kmh or 0.0
    if w > 35:
        score = max(0, score - 25)
    elif w > 20:
        score = max(0, score - 12)

    # Humedad — evaporación lenta, riesgo de manchas de agua
    h = humidity or 50.0
    if h > 80:
        score = max(0, score - 30)   # was -15
    elif h > 70:
        score = max(0, score - 18)   # new tier
    elif h > 65:
        score = max(0, score - 8)    # was -7

    # Veto: humedad ≥70 % → sin "Excelente" (evaporación insuficiente)
    if humidity is not None and humidity >= 70:
        score = min(score, 74)

    # Veto: la penalización de arriba solo resta puntos — con temperatura,
    # viento y humedad ideales, lluvia leve (p.ej. 0.5mm) no alcanza a bajar
    # el score fuera del rango "Excelente". Cualquier lluvia real en curso
    # saca el "Excelente" del lavado del auto.
    if p > 0:
        score = min(score, 74)

    label, color = _label_and_color(score)

    if p > 5:
        headline = "Lluvia prevista — mejor otro día"
    elif p > 0:
        headline = "Precipitación posible"
    elif humidity is not None and humidity >= 80:
        headline = "Humedad alta — secado lento"
    elif score >= 75:
        headline = "Ideal para lavar"
    elif score >= 50:
        headline = "Condiciones aceptables"
    else:
        headline = "No recomendado"

    if t is not None:
        reason = f"{p:.0f}mm lluvia · {t:.0f}°C máx · {w:.0f} km/h viento"
    else:
        reason = "Datos insuficientes"

    return ToolResult(
        tool="lavar-coche",
        score=score,
        label=label,
        color=color,
        headline=headline,
        reason=reason,
        temp=temp_max_c,
        humidity=humidity,
        wind_speed=wind_speed_kmh,
        precip=precip_mm,
    )
