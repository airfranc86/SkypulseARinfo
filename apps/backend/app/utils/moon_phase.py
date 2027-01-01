"""Cálculo de fase lunar usando el algoritmo Meeus simplificado — sin I/O externo."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from math import acos, asin, cos, degrees, pi, radians, sin


@dataclass(frozen=True)
class MoonPhaseInfo:
    name: str          # Nombre en español
    illumination: float  # 0.0 - 1.0
    icon: str          # Nombre Meteocons sin extensión


# Epoch de referencia: Luna Nueva conocida — 2000-01-06 18:14 UTC
_NEW_MOON_EPOCH = datetime(2000, 1, 6, 18, 14, 0, tzinfo=timezone.utc)
_SYNODIC_MONTH = 29.530588853  # días

_PHASES = [
    (0.00, 0.06, "Nueva",              "moon-new"),
    (0.06, 0.19, "Creciente",          "moon-waxing-crescent"),
    (0.19, 0.31, "Cuarto creciente",   "moon-first-quarter"),
    (0.31, 0.44, "Gibosa creciente",   "moon-waxing-gibbous"),
    (0.44, 0.56, "Llena",              "moon-full"),
    (0.56, 0.69, "Gibosa menguante",   "moon-waning-gibbous"),
    (0.69, 0.81, "Cuarto menguante",   "moon-last-quarter"),
    (0.81, 1.00, "Menguante",          "moon-waning-crescent"),
]


def compute_moon_phase(date: datetime) -> MoonPhaseInfo:
    """
    Calcula la fase lunar para una fecha dada.

    Algoritmo: Meeus simplificado.
    1. Días desde la luna nueva de referencia (2000-01-06 18:14 UTC).
    2. Mes sinódico = 29.530588853 días.
    3. phase_fraction = (días % sinódico) / sinódico   → [0, 1)
    4. illumination = (1 - cos(2π * phase_fraction)) / 2  → [0, 1]
    5. Mapeo a 8 fases con nombres en español + íconos Meteocons.
    """
    if date.tzinfo is None:
        date = date.replace(tzinfo=timezone.utc)

    days_since = (date - _NEW_MOON_EPOCH).total_seconds() / 86400.0
    phase_fraction = (days_since % _SYNODIC_MONTH) / _SYNODIC_MONTH

    illumination = (1 - cos(2 * pi * phase_fraction)) / 2

    for lo, hi, name, icon in _PHASES:
        if lo <= phase_fraction < hi:
            return MoonPhaseInfo(name=name, illumination=round(illumination, 4), icon=icon)

    # Cierre del último segmento (phase_fraction muy próximo a 1.0)
    return MoonPhaseInfo(name="Menguante", illumination=round(illumination, 4), icon="moon-waning-crescent")


# ---------------------------------------------------------------------------
# Moon position — para dibujar el punto lunar en el arco del día
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class MoonPositionInfo:
    position_pct: float | None       # 0.0 = moonrise, 1.0 = moonset (None si no calculable)
    moonrise_label: str | None       # "21:34" en hora local Argentina
    moonset_label: str | None        # "08:15" en hora local Argentina
    is_above_horizon: bool           # True si la luna está ahora sobre el horizonte


def _jd(dt: datetime) -> float:
    """Julian Day Number desde datetime UTC-aware."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    y, m = dt.year, dt.month
    d = dt.day + (dt.hour + dt.minute / 60 + dt.second / 3600) / 24
    if m <= 2:
        y -= 1
        m += 12
    A = int(y / 100)
    B = 2 - A + int(A / 4)
    return int(365.25 * (y + 4716)) + int(30.6001 * (m + 1)) + d + B - 1524.5


def _moon_ra_dec(jd: float) -> tuple[float, float]:
    """
    RA (horas) y Dec (grados) de la Luna — algoritmo Meeus simplificado.
    Precisión ~1°, suficiente para arco visual.
    """
    T = (jd - 2451545.0) / 36525.0

    # Longitud media de la Luna
    Lp = 218.3164477 + 481267.88123421 * T
    # Elongación media (Luna − Sol)
    D = 297.8501921 + 445267.1114034 * T
    # Anomalía media de la Luna
    M = 134.9633964 + 477198.8675055 * T
    # Argumento de latitud de la Luna
    F = 93.2720950 + 483202.0175233 * T
    # Anomalía media del Sol
    Ms = 357.5291092 + 35999.0502909 * T

    # Longitud eclíptica (correcciones principales)
    lam = (Lp
           + 6.289 * sin(radians(M))
           + 1.274 * sin(radians(2 * D - M))   # evección
           + 0.658 * sin(radians(2 * D))       # variación
           + 0.214 * sin(radians(2 * M))
           - 0.186 * sin(radians(Ms))          # ecuación anual
           - 0.114 * sin(radians(2 * F))       # reducción a la eclíptica
           )
    lam = lam % 360

    # Latitud eclíptica
    beta = (5.128 * sin(radians(F))
            + 0.281 * sin(radians(M + F))
            + 0.278 * sin(radians(M - F))
            + 0.173 * sin(radians(2 * D - F))
            )

    # Oblicuidad de la eclíptica
    eps = 23.4393 - 0.0000004 * T

    # Convertir eclíptica → ecuatorial
    lam_r = radians(lam)
    beta_r = radians(beta)
    eps_r = radians(eps)

    sin_dec = sin(beta_r) * cos(eps_r) + cos(beta_r) * sin(eps_r) * sin(lam_r)
    dec = degrees(asin(sin_dec))

    cos_ra = cos(lam_r) * cos(beta_r) / cos(radians(dec))
    sin_ra = (sin(lam_r) * cos(eps_r) * cos(beta_r) - sin(beta_r) * sin(eps_r))
    ra = degrees(acos(max(-1.0, min(1.0, cos_ra))))
    if sin_ra < 0:
        ra = 360 - ra
    ra_hours = ra / 15.0

    return ra_hours, dec


def _gmst(jd: float) -> float:
    """Greenwich Mean Sidereal Time en horas."""
    T = (jd - 2451545.0) / 36525.0
    gmst = 280.46061837 + 360.98564736629 * (jd - 2451545.0) + 0.000387933 * T * T
    return (gmst % 360) / 15.0  # en horas


# Altura del centro de la Luna al salir o ponerse: paralaje menos refracción y semidiámetro.
_MOON_HORIZON_DEG = 0.125
_AR_TZ = timezone(timedelta(hours=-3))
# Con pasos de 10 minutos, interpolar entre dos muestras deja un error menor a 1 minuto.
_SCAN_STEP = timedelta(minutes=10)


def _moon_height(moment: datetime, lat: float, lon: float) -> float:
    """Grados de la Luna sobre el horizonte de salida y puesta (negativo: está abajo)."""
    jd = _jd(moment.astimezone(timezone.utc))
    ra, dec = _moon_ra_dec(jd)
    hour_angle = radians((((_gmst(jd) + lon / 15.0) % 24) - ra) * 15)
    lat_r, dec_r = radians(lat), radians(dec)
    altitude = asin(sin(lat_r) * sin(dec_r) + cos(lat_r) * cos(dec_r) * cos(hour_angle))
    return degrees(altitude) - _MOON_HORIZON_DEG


def _horizon_crossings(
    start: datetime, end: datetime, lat: float, lon: float
) -> list[tuple[datetime, bool]]:
    """Momentos entre start y end en que la Luna sale (True) o se pone (False)."""
    crossings: list[tuple[datetime, bool]] = []
    moment, height = start, _moon_height(start, lat, lon)
    while moment < end:
        next_moment = moment + _SCAN_STEP
        next_height = _moon_height(next_moment, lat, lon)
        if (next_height > 0) != (height > 0):
            fraction = height / (height - next_height)
            crossings.append((moment + fraction * _SCAN_STEP, next_height > 0))
        moment, height = next_moment, next_height
    return crossings


def _label(moment: datetime | None) -> str | None:
    """Hora local argentina "HH:MM", redondeada al minuto."""
    if moment is None:
        return None
    return (moment + timedelta(seconds=30)).astimezone(_AR_TZ).strftime("%H:%M")


def compute_moon_position(now_utc: datetime, lat: float, lon: float) -> MoonPositionInfo:
    """
    Calcula posición de la Luna para la ubicación y momento dados.

    moonrise_label y moonset_label son la salida y la puesta del día local argentino
    (None si ese día no ocurre). position_pct es el avance del paso actual sobre el
    horizonte, que puede haber empezado el día anterior (None si está abajo).
    """
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)

    day_start = now_utc.astimezone(_AR_TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    day_end = day_start + timedelta(days=1)
    # Un día de margen a cada lado contiene el paso actual en latitudes argentinas.
    crossings = _horizon_crossings(day_start - timedelta(days=1), day_end + timedelta(days=1), lat, lon)

    today = [(t, rising) for t, rising in crossings if day_start <= t < day_end]
    rise = next((t for t, rising in today if rising), None)
    moonset = next((t for t, rising in today if not rising), None)

    before = [crossing for crossing in crossings if crossing[0] <= now_utc]
    after = [crossing for crossing in crossings if crossing[0] > now_utc]
    is_above = before[-1][1] if before else _moon_height(now_utc, lat, lon) > 0

    position_pct = None
    if is_above and before and after:
        position_pct = (now_utc - before[-1][0]) / (after[0][0] - before[-1][0])

    return MoonPositionInfo(
        position_pct=position_pct,
        moonrise_label=_label(rise),
        moonset_label=_label(moonset),
        is_above_horizon=is_above,
    )
