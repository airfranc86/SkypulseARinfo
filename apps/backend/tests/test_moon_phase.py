"""Tests para compute_moon_phase — verificación contra fechas conocidas."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from app.utils.moon_phase import (
    MoonPhaseInfo,
    MoonPositionInfo,
    compute_moon_phase,
    compute_moon_position,
)


# ---------------------------------------------------------------------------
# Casos conocidos (extraídos de almanaque astronómico)
# ---------------------------------------------------------------------------

# Luna Nueva: 2024-01-11 11:57 UTC
KNOWN_NEW_MOON = datetime(2024, 1, 11, 11, 57, 0, tzinfo=timezone.utc)

# Luna Llena: 2024-01-25 17:54 UTC
KNOWN_FULL_MOON = datetime(2024, 1, 25, 17, 54, 0, tzinfo=timezone.utc)

# Cuarto Creciente: ~2024-01-17 22:52 UTC (a ~7 días de luna nueva)
KNOWN_FIRST_QUARTER = datetime(2024, 1, 17, 22, 52, 0, tzinfo=timezone.utc)

# Cuarto Menguante: ~2024-02-02 23:18 UTC (a ~7 días de luna llena)
KNOWN_LAST_QUARTER = datetime(2024, 2, 2, 23, 18, 0, tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# Tipo de retorno
# ---------------------------------------------------------------------------

def test_returns_moon_phase_info():
    result = compute_moon_phase(datetime(2024, 1, 15, tzinfo=timezone.utc))
    assert isinstance(result, MoonPhaseInfo)


def test_fields_present():
    result = compute_moon_phase(datetime(2024, 1, 15, tzinfo=timezone.utc))
    assert result.name
    assert result.icon
    assert 0.0 <= result.illumination <= 1.0


# ---------------------------------------------------------------------------
# Fases conocidas
# ---------------------------------------------------------------------------

def test_new_moon_illumination_near_zero():
    result = compute_moon_phase(KNOWN_NEW_MOON)
    assert result.illumination < 0.10, f"Illumination={result.illumination} debería ser cercana a 0 en luna nueva"


def test_new_moon_name():
    result = compute_moon_phase(KNOWN_NEW_MOON)
    assert result.name == "Nueva"


def test_new_moon_icon():
    result = compute_moon_phase(KNOWN_NEW_MOON)
    assert result.icon == "moon-new"


def test_full_moon_illumination_near_one():
    result = compute_moon_phase(KNOWN_FULL_MOON)
    assert result.illumination > 0.90, f"Illumination={result.illumination} debería ser cercana a 1 en luna llena"


def test_full_moon_name():
    result = compute_moon_phase(KNOWN_FULL_MOON)
    assert result.name == "Llena"


def test_full_moon_icon():
    result = compute_moon_phase(KNOWN_FULL_MOON)
    assert result.icon == "moon-full"


def test_first_quarter_phase():
    result = compute_moon_phase(KNOWN_FIRST_QUARTER)
    # ~7 días después de luna nueva → cuarto creciente o gibosa creciente
    assert result.name in ("Cuarto creciente", "Gibosa creciente", "Creciente")


def test_last_quarter_phase():
    result = compute_moon_phase(KNOWN_LAST_QUARTER)
    # ~7 días después de luna llena → cuarto menguante o gibosa menguante
    assert result.name in ("Cuarto menguante", "Gibosa menguante")


def test_waning_crescent_is_called_menguante():
    """~3 días antes de la luna nueva (fracción ~0.90): luna menguante, no "creciente"."""
    result = compute_moon_phase(datetime(2024, 1, 8, 12, 0, tzinfo=timezone.utc))
    assert result.name == "Menguante"
    assert result.icon == "moon-waning-crescent"


def test_waxing_crescent_is_called_creciente():
    """~3 días después de la luna nueva (fracción ~0.10): creciente."""
    result = compute_moon_phase(datetime(2024, 1, 14, 12, 0, tzinfo=timezone.utc))
    assert result.name == "Creciente"
    assert result.icon == "moon-waxing-crescent"


def test_phase_names_are_the_expected_eight_across_a_month():
    """Recorrido de un mes lunar: el conjunto de nombres es exactamente el de las 8 fases."""
    import datetime as dt
    names = {compute_moon_phase(KNOWN_NEW_MOON + dt.timedelta(hours=6 * i)).name for i in range(120)}
    assert names == {
        "Nueva", "Creciente", "Cuarto creciente", "Gibosa creciente",
        "Llena", "Gibosa menguante", "Cuarto menguante", "Menguante",
    }


# ---------------------------------------------------------------------------
# Propiedad: illumination monotónica desde nueva → llena
# ---------------------------------------------------------------------------

def test_illumination_increases_new_to_full():
    """La iluminación debe crecer entre luna nueva y luna llena."""
    t_new = KNOWN_NEW_MOON
    t_mid = datetime(2024, 1, 18, tzinfo=timezone.utc)   # ~7 días
    t_full = KNOWN_FULL_MOON
    ill_new = compute_moon_phase(t_new).illumination
    ill_mid = compute_moon_phase(t_mid).illumination
    ill_full = compute_moon_phase(t_full).illumination
    assert ill_new < ill_mid < ill_full


# ---------------------------------------------------------------------------
# Naive datetime (sin tzinfo) — debe manejarse sin crash
# ---------------------------------------------------------------------------

def test_naive_datetime_does_not_crash():
    naive = datetime(2024, 6, 22, 12, 0, 0)  # sin tzinfo
    result = compute_moon_phase(naive)
    assert isinstance(result, MoonPhaseInfo)


# ---------------------------------------------------------------------------
# Fechas históricas y futuras
# ---------------------------------------------------------------------------

def test_historical_date():
    """Fecha histórica lejana (año 1900) no debe crashear."""
    result = compute_moon_phase(datetime(1900, 1, 1, tzinfo=timezone.utc))
    assert isinstance(result, MoonPhaseInfo)
    assert 0.0 <= result.illumination <= 1.0


def test_future_date():
    """Fecha futura (año 2100) no debe crashear."""
    result = compute_moon_phase(datetime(2100, 1, 1, tzinfo=timezone.utc))
    assert isinstance(result, MoonPhaseInfo)
    assert 0.0 <= result.illumination <= 1.0


# ---------------------------------------------------------------------------
# Todas las fases tienen icon válido (no vacío)
# ---------------------------------------------------------------------------

def test_all_returned_icons_are_non_empty():
    """Recorrer 30 días desde luna nueva y verificar que todos los iconos son válidos."""
    import datetime as dt
    valid_icons = {
        "moon-new", "moon-waxing-crescent", "moon-first-quarter",
        "moon-waxing-gibbous", "moon-full", "moon-waning-gibbous",
        "moon-last-quarter", "moon-waning-crescent",
    }
    for day in range(30):
        d = KNOWN_NEW_MOON + dt.timedelta(days=day)
        result = compute_moon_phase(d)
        assert result.icon in valid_icons, f"Día {day}: icon '{result.icon}' no reconocido"


# ---------------------------------------------------------------------------
# compute_moon_position() — tests de contrato (S-14)
# ---------------------------------------------------------------------------

BUENOS_AIRES_LAT = -34.6037
BUENOS_AIRES_LON = -58.3816


def test_compute_moon_position_returns_correct_type():
    """Contrato: retorna MoonPositionInfo en casos normales."""
    now = datetime(2024, 1, 25, 17, 54, 0, tzinfo=timezone.utc)
    result = compute_moon_position(now, BUENOS_AIRES_LAT, BUENOS_AIRES_LON)
    assert isinstance(result, MoonPositionInfo)


def test_moon_moonrise_label_format():
    """Cuando hay rise/set definidos, el formato es HH:MM (5 chars con ':' en índice 2)."""
    now = datetime(2024, 1, 25, 20, 0, 0, tzinfo=timezone.utc)
    result = compute_moon_position(now, BUENOS_AIRES_LAT, BUENOS_AIRES_LON)
    if result.moonrise_label is not None:
        assert len(result.moonrise_label) == 5
        assert result.moonrise_label[2] == ":"
    if result.moonset_label is not None:
        assert len(result.moonset_label) == 5
        assert result.moonset_label[2] == ":"


def test_position_pct_none_when_below_horizon():
    """Contrato: position_pct es None si la luna no está sobre el horizonte."""
    now = datetime(2024, 1, 25, 6, 0, 0, tzinfo=timezone.utc)
    result = compute_moon_position(now, BUENOS_AIRES_LAT, BUENOS_AIRES_LON)
    if not result.is_above_horizon:
        assert result.position_pct is None


def test_naive_datetime_handled():
    """Datetime sin tzinfo: la función lo trata como UTC sin crashear."""
    naive = datetime(2024, 6, 22, 12, 0, 0)
    result = compute_moon_position(naive, BUENOS_AIRES_LAT, BUENOS_AIRES_LON)
    assert isinstance(result, MoonPositionInfo)


def test_polar_coordinates_no_crash():
    """Coordenadas polares: no debe lanzar excepción, retorna estructura válida."""
    now = datetime(2024, 1, 25, 12, 0, 0, tzinfo=timezone.utc)
    result = compute_moon_position(now, lat=-89.9, lon=0.0)
    assert isinstance(result, MoonPositionInfo)


# ---------------------------------------------------------------------------
# compute_moon_position() — horas contra el Observatorio Naval de EE. UU.
# https://aa.usno.navy.mil/api/rstt/oneday (coords=-34.60,-58.40, tz=-3)
# ---------------------------------------------------------------------------

ART = timezone(timedelta(hours=-3))


def _at(day: int, hour: int, minute: int = 0) -> datetime:
    """Un momento de enero de 2027 en hora local argentina."""
    return datetime(2027, 1, day, hour, minute, tzinfo=ART)


def _position(moment: datetime) -> MoonPositionInfo:
    return compute_moon_position(moment, BUENOS_AIRES_LAT, BUENOS_AIRES_LON)


def _minutes(label: str) -> int:
    hours, minutes = label.split(":")
    return int(hours) * 60 + int(minutes)


@pytest.mark.parametrize(
    "day, rise, moonset",
    [
        (1, "01:02", "14:59"),
        (8, "06:17", "20:58"),
        (15, "13:10", None),  # ese día la luna no se pone
        (22, "20:29", "05:53"),
    ],
)
def test_rise_and_set_match_the_observatory(day, rise, moonset):
    result = _position(_at(day, 12))

    for label, expected in ((result.moonrise_label, rise), (result.moonset_label, moonset)):
        if expected is None:
            assert label is None
        else:
            assert abs(_minutes(label) - _minutes(expected)) <= 2


def test_times_do_not_change_with_the_hour_asked():
    results = [_position(_at(1, hour)) for hour in (0, 6, 12, 18, 23)]

    assert len({(r.moonrise_label, r.moonset_label) for r in results}) == 1


# Subió a las 01:03 y se pone a las 14:59.
@pytest.mark.parametrize("hour, minute, expected", [(1, 15, 0.01), (8, 0, 0.50), (14, 45, 0.98)])
def test_position_follows_the_current_pass(hour, minute, expected):
    result = _position(_at(1, hour, minute))

    assert result.is_above_horizon
    assert result.position_pct == pytest.approx(expected, abs=0.02)


def test_no_position_once_the_moon_has_set():
    result = _position(_at(1, 15, 30))

    assert result.is_above_horizon is False
    assert result.position_pct is None


def test_position_of_a_pass_that_crosses_midnight():
    late = _position(_at(22, 23))
    early = _position(_at(23, 2))

    assert late.is_above_horizon and early.is_above_horizon
    assert 0.0 < late.position_pct < early.position_pct < 1.0


def test_moon_that_never_crosses_the_horizon_has_no_times():
    # En el polo la luna pasa días enteros arriba o abajo.
    result = compute_moon_position(_at(1, 12), lat=-89.9, lon=0.0)

    assert (result.moonrise_label, result.moonset_label, result.position_pct) == (None, None, None)
