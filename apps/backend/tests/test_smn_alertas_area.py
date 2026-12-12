"""Tests for the `area` field of SMN alerts (CAP info/area: areaDesc + geocode)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient

import app.services.smn_alertas as service
from app.schemas.smn_alertas import SmnAlerta, SmnAlertasResponse
from app.services.smn_alertas import filtrar_por_area, parse_cap_alert

_FIXTURES = Path(__file__).parent / "fixtures" / "smn_cap"
_STORM = "CAP_20261006090946_Tormenta_Llanura_alertas_alertas_10.xml"
_PATCH_TARGET = "app.routers.smn_alertas.get_smn_alertas"


def _cap(area_xml: str) -> bytes:
    """The real fixture with its <area> block replaced (polygon kept: it is required)."""
    text = (_FIXTURES / _STORM).read_text(encoding="utf-8")
    start, end = text.index("<area>"), text.index("</area>") + len("</area>")
    polygon = "<polygon>-31.4,-64.2 -31.4,-64.1 -31.5,-64.1 -31.4,-64.2</polygon>"
    return (text[:start] + area_xml.format(polygon=polygon) + text[end:]).encode()


def test_empty_area_desc_yields_no_area():
    # The real SMN feed ships an empty <areaDesc>: no area, nothing invented.
    alert = parse_cap_alert((_FIXTURES / _STORM).read_bytes())
    assert alert.alerta.area is None


def test_area_desc_and_geocodes_are_read():
    xml = _cap(
        "<area><areaDesc>Córdoba Capital</areaDesc>"
        "<geocode><valueName>UGC</valueName><value>ARC001</value></geocode>"
        "<geocode><valueName>PROV</valueName><value>X</value></geocode>"
        "{polygon}</area>"
    )
    area = parse_cap_alert(xml).alerta.area
    assert area is not None
    assert area.descripcion == "Córdoba Capital"
    assert [(g.nombre, g.valor) for g in area.codigos] == [
        ("UGC", "ARC001"),
        ("PROV", "X"),
    ]


def test_several_areas_are_merged():
    xml = _cap(
        "<area><areaDesc>Capital</areaDesc>{polygon}</area>"
        "<area><areaDesc>Punilla</areaDesc>"
        "<geocode><valueName>UGC</valueName><value>2</value></geocode>{polygon}</area>"
    )
    area = parse_cap_alert(xml).alerta.area
    assert area is not None
    assert area.descripcion == "Capital; Punilla"
    assert len(area.codigos) == 1


def test_geocode_without_description_still_gives_area():
    xml = _cap(
        "<area><areaDesc></areaDesc>"
        "<geocode><valueName>UGC</valueName><value>9</value></geocode>{polygon}</area>"
    )
    area = parse_cap_alert(xml).alerta.area
    assert area is not None and area.descripcion is None
    assert area.codigos[0].valor == "9"


def test_malformed_geocode_is_ignored_not_fatal():
    xml = _cap(
        "<area><areaDesc>Capital</areaDesc>"
        "<geocode><valueName>UGC</valueName></geocode>{polygon}</area>"
    )
    area = parse_cap_alert(xml).alerta.area
    assert area is not None and area.codigos == []


def test_area_is_capped():
    codes = "".join(
        f"<geocode><valueName>K</valueName><value>{i}</value></geocode>"
        for i in range(500)
    )
    xml = _cap(f"<area><areaDesc>{'x' * 5000}</areaDesc>{codes}{{polygon}}</area>")
    area = parse_cap_alert(xml).alerta.area
    assert area is not None
    assert len(area.codigos) <= 50
    assert area.descripcion is not None and len(area.descripcion) <= 500


def _alerta(area_desc: str | None) -> SmnAlerta:
    area = {"descripcion": area_desc, "codigos": []} if area_desc is not None else None
    return SmnAlerta(
        nivel="amarillo",
        tipo="Tormentas",
        fecha_desde=None,
        fecha_hasta=None,
        descripcion="x",
        area=area,  # type: ignore[arg-type]
    )


def test_filter_is_accent_and_case_insensitive():
    cba, mza, sin_area = _alerta("Córdoba Capital"), _alerta("Mendoza"), _alerta(None)
    assert filtrar_por_area([cba, mza, sin_area], "cordoba") == [cba]


def test_filter_blank_returns_everything():
    alertas = [_alerta("Mendoza"), _alerta(None)]
    assert filtrar_por_area(alertas, "  ") == alertas
    assert filtrar_por_area(alertas, None) == alertas


@pytest.mark.asyncio
@pytest.mark.integration
async def test_endpoint_returns_area_and_keeps_old_fields(async_client: AsyncClient):
    alerta = SmnAlerta(
        nivel="naranja",
        tipo="Tormentas",
        fecha_desde=datetime(2026, 10, 7, tzinfo=timezone.utc),
        fecha_hasta=None,
        descripcion="d",
        severidad="Severe",
        area={"descripcion": "Córdoba Capital", "codigos": [{"nombre": "UGC", "valor": "1"}]},  # type: ignore[arg-type]
    )
    resp = SmnAlertasResponse(
        alertas=[alerta], available=True, fetched_at=datetime.now(timezone.utc)
    )
    with patch(_PATCH_TARGET, new_callable=AsyncMock, return_value=resp):
        data = (await async_client.get("/api/alertas-smn")).json()
    a = data["alertas"][0]
    assert a["area"] == {
        "descripcion": "Córdoba Capital",
        "codigos": [{"nombre": "UGC", "valor": "1"}],
    }
    assert {"nivel", "tipo", "fecha_desde", "fecha_hasta", "descripcion", "severidad", "instruccion"} <= a.keys()


@pytest.mark.asyncio
@pytest.mark.integration
async def test_endpoint_area_param_filters(async_client: AsyncClient):
    resp = SmnAlertasResponse(
        alertas=[_alerta("Córdoba Capital"), _alerta("Mendoza"), _alerta(None)],
        available=True,
        fetched_at=datetime.now(timezone.utc),
    )
    with patch(_PATCH_TARGET, new_callable=AsyncMock, return_value=resp):
        data = (await async_client.get("/api/alertas-smn?area=cordoba")).json()
    assert [a["area"]["descripcion"] for a in data["alertas"]] == ["Córdoba Capital"]
    assert data["available"] is True


def test_service_module_has_no_print():
    assert "print(" not in Path(service.__file__).read_text(encoding="utf-8")
