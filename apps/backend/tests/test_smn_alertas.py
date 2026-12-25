"""Tests for the SMN CAP alert client: parser, geometry, incremental cache, availability.

The CAP fixtures are real SMN documents (see tests/fixtures/smn_cap/README.md).
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
import respx

import app.core.http_client as http_client_module
import app.services.smn_alertas as mod
from app.core.upstash import UpstashUnavailableError
from app.core.config import settings
from app.services.smn_alertas import (
    CapParseError,
    get_smn_alertas,
    parse_cap_alert,
    parse_feed_items,
    point_in_polygon,
    severity_to_nivel,
)

_FIXTURES = Path(__file__).parent / "fixtures" / "smn_cap"
_FEED_URL = "https://ssl.smn.gob.ar/CAP/AR.php"
_DOCS_BASE = "https://ssl.smn.gob.ar/feeds/CAP/xml_generados/"
_AR = timezone(timedelta(hours=-3))
_HEAT_PATH = "www3.smn.gob.ar/feeds/CAP/oladecalor/87803_cap_es.xml"

STORM_SEVERE = (
    "CAP_20261006090946_Tormenta_Llanura_alertas_alertas_1.xml"  # contains Rio Cuarto
)
STORM_CORDOBA = (
    "CAP_20261006090946_Tormenta_Llanura_alertas_alertas_10.xml"  # Moderate, Cordoba
)
STORM_BUENOS_AIRES = (
    "CAP_20261006090946_Tormenta_Llanura_alertas_alertas_26.xml"  # Moderate, CABA
)
SNOW_SEVERE = "CAP_20261006090947_Nevada_Cordillera_alertas_alertas_1.xml"
ZONDA = "CAP_20261006090946_Zonda_Cordillera_alertas_alertas_1.xml"
ALL_DOCS = (STORM_SEVERE, STORM_CORDOBA, STORM_BUENOS_AIRES, SNOW_SEVERE, ZONDA)

RIO_CUARTO = (-33.1235, -64.3493)
CORDOBA = (-31.4135, -64.181)
BUENOS_AIRES = (-34.6037, -58.3816)
USHUAIA = (-54.8019, -68.303)


def _load(name: str) -> bytes:
    return (_FIXTURES / name).read_bytes()


def _variant(name: str, *replacements: tuple[str, str]) -> bytes:
    """A fixture with literal text replacements (each must match, or the test is wrong)."""
    text = _load(name).decode("utf-8")
    for old, new in replacements:
        assert old in text, f"{old!r} not in {name}"
        text = text.replace(old, new)
    return text.encode("utf-8")


def _url(name: str) -> str:
    return _DOCS_BASE + name


def _rss(*urls: str) -> bytes:
    items = "".join(
        f"<item><title>t</title><link>{u}</link><guid>{u}</guid></item>" for u in urls
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<rss version="2.0"><channel><title>SMN</title>{items}</channel></rss>'
    ).encode("utf-8")


def _feed_response(*names: str) -> httpx.Response:
    return httpx.Response(200, content=_rss(*[_url(n) for n in names]))


def _doc_route(mock: respx.MockRouter, name: str, body: bytes | None = None):
    return mock.get(_url(name)).mock(
        return_value=httpx.Response(200, content=_load(name) if body is None else body)
    )


def _html_page() -> httpx.Response:
    """What the SMN sometimes answers on the feed URL instead of the RSS."""
    return httpx.Response(
        200,
        content=b"<!DOCTYPE html><html><head><title>RSS CAP SMN</title></head></html>",
        headers={"content-type": "text/html; charset=UTF-8"},
    )


# The HTML the SMN serves on the feed URL while there is nothing to warn about
# (captured on 2026-12-10, styles and the Cloudflare script trimmed).
_NO_ALERTS_BODY = (
    b'<!DOCTYPE html>\n<html>\n<head>\n<meta charset="UTF-8">\n'
    b"<title>RSS CAP SMN</title>\n</head>\n<body>\n"
    b"<h1>Servicio Meteorologico Nacional - RSS CAP</h1>\n"
    b'<div class="item">\n<div class="titulo">Sin Avisos Meteorologicos</div>\n'
    b'<div class="descripcion">No se han emitido Avisos Meteorologicos en la '
    b"REPUBLICA ARGENTINA</div>\n</div>\n</body>\n</html>\n"
)


def _no_alerts_page(body: bytes = _NO_ALERTS_BODY) -> httpx.Response:
    return httpx.Response(
        200, content=body, headers={"content-type": "text/html; charset=UTF-8"}
    )


def _mock_outcome(route, outcome: httpx.Response | Exception) -> None:
    """Make `route` answer with a response or raise a transport error."""
    if isinstance(outcome, Exception):
        route.mock(side_effect=outcome)
    else:
        route.mock(return_value=outcome)


class _Clock:
    def __init__(self, start: datetime) -> None:
        self.now = start
        self.mono = 1000.0

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)
        self.mono += seconds


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> _Clock:
    """Controllable wall and monotonic clocks, starting 2026-10-06 12:00 (Argentina)."""
    fake = _Clock(datetime(2026, 10, 6, 12, 0, tzinfo=_AR))
    monkeypatch.setattr(mod, "_utcnow", lambda: fake.now)
    monkeypatch.setattr(mod, "_monotonic", lambda: fake.mono)
    return fake


@pytest.fixture(autouse=True)
def _clean_state(monkeypatch: pytest.MonkeyPatch):
    """The feed cache is module-level state: reset it around every test.

    The pause between feed attempts is zeroed so a rejected feed does not slow the suite.
    """
    monkeypatch.setattr(mod, "_FEED_RETRY_PAUSE_SECONDS", 0.0, raising=False)
    monkeypatch.setattr(mod, "_FEED_SERVER_ERROR_PAUSE_SECONDS", 0.0, raising=False)
    mod.reset_cache()
    yield
    mod.reset_cache()


# ---------------------------------------------------------------------------
# Severity -> nivel
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("severity", "nivel"),
    [
        ("Severe", "naranja"),  # verified by the owner
        ("Moderate", "amarillo"),  # assumption
        ("Extreme", "rojo"),  # assumption
        ("Minor", "otro"),
        ("Unknown", "otro"),
        ("", "otro"),
        (None, "otro"),
        ("severe", "naranja"),
        (" Severe ", "naranja"),
        ("algo nuevo", "otro"),
    ],
)
def test_severity_to_nivel(severity: str | None, nivel: str):
    assert severity_to_nivel(severity) == nivel


# ---------------------------------------------------------------------------
# CAP parser (real documents)
# ---------------------------------------------------------------------------


class TestParseCapAlert:
    def test_severe_storm_fields(self):
        cap = parse_cap_alert(_load(STORM_SEVERE))
        alerta = cap.alerta
        assert cap.status == "Actual"
        assert alerta.nivel == "naranja"
        assert alerta.severidad == "Severe"
        assert alerta.tipo == "Tormentas"
        assert alerta.fecha_desde == datetime(2026, 10, 7, 3, 0, tzinfo=_AR)
        assert alerta.fecha_hasta == datetime(2026, 10, 7, 8, 59, 59, tzinfo=_AR)

    def test_numeric_character_references_are_decoded(self):
        alerta = parse_cap_alert(_load(STORM_SEVERE)).alerta
        assert alerta.descripcion.startswith(
            "El área será afectada por lluvias y tormentas"
        )
        assert alerta.instruccion is not None
        assert alerta.instruccion.startswith("1- Seguí las instrucciones")

    def test_polygon_is_parsed_without_the_closing_vertex(self):
        cap = parse_cap_alert(_load(STORM_SEVERE))
        assert len(cap.polygons) == 1
        polygon = cap.polygons[0]
        assert (
            len(polygon) == 95
        )  # 96 vertices in the document, the last repeats the first
        assert polygon[0] == (-32.82, -63.56)
        assert polygon[0] != polygon[-1]

    @pytest.mark.parametrize(
        ("name", "tipo", "nivel", "severidad"),
        [
            (SNOW_SEVERE, "Nevadas", "naranja", "Severe"),
            (ZONDA, "Viento Zonda", "amarillo", "Moderate"),
            (STORM_CORDOBA, "Tormentas", "amarillo", "Moderate"),
        ],
    )
    def test_other_fixtures(self, name: str, tipo: str, nivel: str, severidad: str):
        alerta = parse_cap_alert(_load(name)).alerta
        assert (alerta.tipo, alerta.nivel, alerta.severidad) == (tipo, nivel, severidad)
        assert alerta.fecha_desde is not None and alerta.fecha_hasta is not None

    def test_missing_description_falls_back_to_headline(self):
        xml = _variant(
            SNOW_SEVERE,
            ("<description>", "<x-description>"),
            ("</description>", "</x-description>"),
        )
        alerta = parse_cap_alert(xml).alerta
        assert alerta.descripcion == "Nevadas"  # the <headline> of the document

    def test_missing_instruction_is_none(self):
        xml = _variant(
            SNOW_SEVERE,
            ("<instruction>", "<x-instruction>"),
            ("</instruction>", "</x-instruction>"),
        )
        assert parse_cap_alert(xml).alerta.instruccion is None

    def test_missing_severity_is_otro_with_no_raw_severity(self):
        xml = _variant(ZONDA, ("<severity>Moderate</severity>", ""))
        alerta = parse_cap_alert(xml).alerta
        assert alerta.nivel == "otro"
        assert alerta.severidad is None

    def test_non_actual_status_is_parsed_but_marked(self):
        cap = parse_cap_alert(
            _variant(ZONDA, ("<status>Actual</status>", "<status>Test</status>"))
        )
        assert cap.status == "Test"

    def test_several_polygons_are_all_kept(self):
        extra = "<polygon>-54.7,-68.5 -54.7,-68.1 -54.9,-68.1 -54.9,-68.5 -54.7,-68.5</polygon>"
        xml = _variant(ZONDA, ("</area>", extra + "</area>"))
        assert len(parse_cap_alert(xml).polygons) == 2

    @pytest.mark.parametrize(
        ("label", "xml"),
        [
            ("not xml", b"definitely not xml"),
            ("truncated", _load(ZONDA)[:300]),
            ("empty", b""),
            ("wrong root", b'<alert xmlns="urn:other"><status>Actual</status></alert>'),
            ("doctype", b'<!DOCTYPE alert [<!ENTITY a "b">]>' + _load(ZONDA)),
            ("entity declaration", b'<!ENTITY x "y">' + _load(ZONDA)),
            ("utf-16", _load(ZONDA).decode("utf-8").encode("utf-16")),
            (
                "utf-16 hiding a doctype",
                (
                    '<!DOCTYPE alert [<!ENTITY a "b">]>' + _load(ZONDA).decode("utf-8")
                ).encode("utf-16"),
            ),
        ],
    )
    def test_unusable_documents_raise(self, label: str, xml: bytes):
        with pytest.raises(CapParseError):
            parse_cap_alert(xml)

    @pytest.mark.parametrize(
        "replacements",
        [
            [("<status>Actual</status>", "")],
            [("<event>Viento Zonda</event>", "")],
            [("<info>", "<x-info>"), ("</info>", "</x-info>")],
            [
                (
                    "<expires>2026-10-07T08:59:59-03:00</expires>",
                    "<expires>mañana</expires>",
                )
            ],
            [
                (
                    "<expires>2026-10-07T08:59:59-03:00</expires>",
                    "<expires>2026-10-07T08:59:59</expires>",
                )
            ],
            [("<onset>2026-10-06T15:00:00-03:00</onset>", "<onset>pronto</onset>")],
        ],
        ids=[
            "missing-status",
            "missing-event",
            "no-info-block",
            "invalid-expires",
            "expires-without-timezone",
            "invalid-onset",
        ],
    )
    def test_malformed_fields_raise(self, replacements: list[tuple[str, str]]):
        with pytest.raises(CapParseError):
            parse_cap_alert(_variant(ZONDA, *replacements))

    @pytest.mark.parametrize(
        "polygon",
        [
            None,  # no <polygon> at all
            "",
            "-32.0,-64.0 -33.0,-64.0",  # two vertices
            "-32.0,abc -33.0,-64.0 -33.0,-65.0",
            "95.0,-64.0 -33.0,-64.0 -33.0,-65.0",  # latitude out of range
            "-32.0,-64.0,5 -33.0,-64.0 -33.0,-65.0",  # three numbers in a vertex
            "nan,-64.0 -33.0,-64.0 -33.0,-65.0",
        ],
    )
    def test_unusable_polygon_raises(self, polygon: str | None):
        replacement = "" if polygon is None else f"<polygon>{polygon}</polygon>"
        text = re.sub(
            r"<polygon>.*?</polygon>", replacement, _load(ZONDA).decode("utf-8")
        )
        with pytest.raises(CapParseError):
            parse_cap_alert(text.encode("utf-8"))


# ---------------------------------------------------------------------------
# Point in polygon
# ---------------------------------------------------------------------------

_SQUARE = ((0.0, 0.0), (0.0, 10.0), (10.0, 10.0), (10.0, 0.0))  # (lat, lon)
_DIAMOND = ((0.0, 5.0), (5.0, 10.0), (10.0, 5.0), (5.0, 0.0))
# A "U" opening to the north: the notch (lat 6..10, lon 4..6) is outside.
_U_SHAPE = (
    (0.0, 0.0),
    (10.0, 0.0),
    (10.0, 4.0),
    (4.0, 4.0),
    (4.0, 6.0),
    (10.0, 6.0),
    (10.0, 10.0),
    (0.0, 10.0),
)


class TestPointInPolygon:
    @pytest.mark.parametrize(
        ("lat", "lon", "expected"),
        [
            (5.0, 5.0, True),
            (0.5, 0.5, True),
            (11.0, 5.0, False),
            (5.0, -1.0, False),
            (-0.1, 5.0, False),
            (5.0, 10.1, False),
            (0.0, 11.0, False),  # collinear with the bottom edge but beyond it
            (10.0, 11.0, False),
        ],
    )
    def test_square(self, lat: float, lon: float, expected: bool):
        assert point_in_polygon(lat, lon, _SQUARE) is expected

    @pytest.mark.parametrize(
        ("lat", "lon"),
        [
            (0.0, 5.0),
            (5.0, 10.0),
            (10.0, 5.0),
            (5.0, 0.0),
            (0.0, 0.0),
            (10.0, 10.0),
            (10.0, 0.0),
            (0.0, 10.0),
        ],
    )
    def test_edges_and_vertices_count_as_inside(self, lat: float, lon: float):
        assert point_in_polygon(lat, lon, _SQUARE) is True

    def test_closing_vertex_is_optional(self):
        closed = _SQUARE + (_SQUARE[0],)
        for lat, lon in [(5.0, 5.0), (11.0, 5.0), (0.0, 5.0)]:
            assert point_in_polygon(lat, lon, closed) == point_in_polygon(
                lat, lon, _SQUARE
            )

    @pytest.mark.parametrize(
        ("lat", "lon", "expected"),
        [
            (5.0, 5.0, True),  # the ray through a vertex of the diamond
            (5.0, 10.0, True),  # on a vertex
            (0.5, 5.0, True),
            (1.0, 1.0, False),  # inside the bounding box, outside the diamond
            (9.0, 9.0, False),
            (5.0, 10.5, False),
        ],
    )
    def test_diamond_with_rays_through_vertices(
        self, lat: float, lon: float, expected: bool
    ):
        assert point_in_polygon(lat, lon, _DIAMOND) is expected

    @pytest.mark.parametrize(
        ("lat", "lon", "expected"),
        [
            (8.0, 5.0, False),  # inside the notch
            (2.0, 5.0, True),  # the base of the U
            (8.0, 2.0, True),  # the left arm
            (8.0, 8.0, True),  # the right arm
            (4.0, 5.0, True),  # on the edge of the notch
        ],
    )
    def test_concave_polygon(self, lat: float, lon: float, expected: bool):
        assert point_in_polygon(lat, lon, _U_SHAPE) is expected

    def test_degenerate_polygons_contain_nothing(self):
        assert point_in_polygon(0.0, 0.0, ()) is False
        assert point_in_polygon(0.0, 0.0, ((0.0, 0.0), (1.0, 1.0))) is False

    def test_real_polygon_contains_rio_cuarto_but_not_other_cities(self):
        polygon = parse_cap_alert(_load(STORM_SEVERE)).polygons[0]
        assert point_in_polygon(*RIO_CUARTO, polygon) is True
        assert point_in_polygon(*CORDOBA, polygon) is False
        assert point_in_polygon(*BUENOS_AIRES, polygon) is False


# ---------------------------------------------------------------------------
# RSS index
# ---------------------------------------------------------------------------


class TestParseFeedItems:
    def test_real_rss_excerpt(self):
        feed = parse_feed_items(_load("rss_excerpt.xml"), _FEED_URL)
        assert feed.skipped == 0
        assert feed.guids == tuple(
            _url(n)
            for n in (
                STORM_SEVERE,
                STORM_CORDOBA,
                STORM_BUENOS_AIRES,
                SNOW_SEVERE,
                ZONDA,
            )
        )

    def test_duplicates_are_collapsed_keeping_order(self):
        urls = [_url(STORM_SEVERE), _url(ZONDA), _url(STORM_SEVERE)]
        feed = parse_feed_items(_rss(*urls), _FEED_URL)
        assert feed.guids == (_url(STORM_SEVERE), _url(ZONDA))
        assert feed.skipped == 0

    def test_link_is_used_when_there_is_no_guid(self):
        xml = f"<rss><channel><item><link>{_url(ZONDA)}</link></item></channel></rss>".encode()
        assert parse_feed_items(xml, _FEED_URL).guids == (_url(ZONDA),)

    @pytest.mark.parametrize(
        "foreign",
        [
            "http://169.254.169.254/latest/meta-data/",
            "https://evil.example.com/CAP/x.xml",
            "http://ssl.smn.gob.ar/feeds/CAP/xml_generados/x.xml",  # other scheme
            "https://ssl.smn.gob.ar.evil.example/x.xml",
        ],
    )
    def test_foreign_origin_urls_are_skipped(self, foreign: str):
        feed = parse_feed_items(_rss(_url(ZONDA), foreign), _FEED_URL)
        assert feed.guids == (_url(ZONDA),)
        assert feed.skipped == 1

    @pytest.mark.parametrize("scheme", ["http", "https"])
    def test_heatwave_documents_are_accepted_over_https(self, scheme: str):
        feed = parse_feed_items(_rss(_url(ZONDA), f"{scheme}://{_HEAT_PATH}"), _FEED_URL)
        assert feed.guids == (_url(ZONDA), f"https://{_HEAT_PATH}")
        assert feed.skipped == 0

    @pytest.mark.parametrize("scheme", ["http", "https"])
    def test_heatwave_documents_on_forms_are_read_from_the_feed_origin(self, scheme: str):
        # forms.smn.gob.ar answered 522 over https on 2026-12-12; the feed origin serves the same path.
        path = "/feeds/CAP/oladecalor/87007_cap_es.xml"
        feed = parse_feed_items(_rss(f"{scheme}://forms.smn.gob.ar{path}"), _FEED_URL)
        assert feed.guids == (f"https://ssl.smn.gob.ar{path}",)
        assert feed.skipped == 0

    @pytest.mark.parametrize(
        "foreign",
        [
            "http://forms.smn.gob.ar/other/x.xml",
            "http://forms.smn.gob.ar/feeds/CAP/%2e%2e/%2e%2e/admin",
            "http://forms.smn.gob.ar.evil.example/feeds/CAP/x.xml",
        ],
    )
    def test_forms_urls_outside_the_cap_folder_are_skipped(self, foreign: str):
        feed = parse_feed_items(_rss(_url(ZONDA), foreign), _FEED_URL)
        assert feed.guids == (_url(ZONDA),)
        assert feed.skipped == 1

    @pytest.mark.parametrize(
        "foreign",
        [
            "http://www3.smn.gob.ar/other/x.xml",  # outside the CAP folder
            "ftp://www3.smn.gob.ar/feeds/CAP/x.xml",
            "http://www3.smn.gob.ar:8080/feeds/CAP/x.xml",
            "http://user@www3.smn.gob.ar/feeds/CAP/x.xml",
            "http://www3.smn.gob.ar.evil.example/feeds/CAP/x.xml",
            "http://www3.smn.gob.ar/feeds/CAP/../../admin",
            "http://www3.smn.gob.ar/feeds/CAP/%2e%2e/%2e%2e/admin",
        ],
    )
    def test_other_urls_on_the_heatwave_host_are_skipped(self, foreign: str):
        feed = parse_feed_items(_rss(_url(ZONDA), foreign), _FEED_URL)
        assert feed.guids == (_url(ZONDA),)
        assert feed.skipped == 1

    def test_item_without_url_is_skipped(self):
        xml = b"<rss><channel><item><title>x</title></item></channel></rss>"
        feed = parse_feed_items(xml, _FEED_URL)
        assert feed.guids == () and feed.skipped == 1

    def test_item_cap(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setattr(mod, "_MAX_FEED_ITEMS", 2)
        feed = parse_feed_items(_rss(*[_url(n) for n in ALL_DOCS]), _FEED_URL)
        assert len(feed.guids) == 2
        assert feed.skipped == 3

    def test_empty_channel_is_valid(self):
        feed = parse_feed_items(
            b"<rss><channel><title>x</title></channel></rss>", _FEED_URL
        )
        assert feed.guids == () and feed.skipped == 0

    @pytest.mark.parametrize(
        "body",
        [
            b"",
            b"<html><body>Bad gateway</body></html>",
            b"not xml",
            b"<rss></rss>",
            "<rss><channel/></rss>".encode("utf-16"),
            b'<!DOCTYPE rss [<!ENTITY a "b">]><rss><channel/></rss>',
        ],
    )
    def test_not_an_rss_feed_raises(self, body: bytes):
        with pytest.raises(CapParseError):
            parse_feed_items(body, _FEED_URL)


# ---------------------------------------------------------------------------
# get_smn_alertas — fetch, filter, cache, availability
# ---------------------------------------------------------------------------


@pytest.mark.integration
class TestGetSmnAlertas:
    async def test_a_heatwave_item_does_not_hide_the_other_alerts(self, clock: _Clock):
        heat_url = f"https://{_HEAT_PATH}"
        with respx.mock(assert_all_called=False) as mock:
            mock.get(_FEED_URL).mock(
                return_value=httpx.Response(200, content=_rss(_url(STORM_SEVERE), f"http://{_HEAT_PATH}"))
            )
            _doc_route(mock, STORM_SEVERE)
            heat = mock.get(heat_url).mock(return_value=httpx.Response(200, content=_load(ZONDA)))
            result = await get_smn_alertas()

        assert heat.call_count == 1
        assert result.available is True
        assert [a.tipo for a in result.alertas] == ["Tormentas", "Viento Zonda"]

    async def test_without_location_returns_every_active_alert(self, clock: _Clock):
        with respx.mock(assert_all_called=False) as mock:
            mock.get(_FEED_URL).mock(return_value=_feed_response(*ALL_DOCS))
            for name in ALL_DOCS:
                _doc_route(mock, name)
            result = await get_smn_alertas()

        assert result.available is True
        assert len(result.alertas) == 5
        assert Counter(a.nivel for a in result.alertas) == {"naranja": 2, "amarillo": 3}
        assert [a.tipo for a in result.alertas] == [
            "Tormentas",
            "Tormentas",
            "Tormentas",
            "Nevadas",
            "Viento Zonda",
        ]
        assert result.fetched_at == clock.now

    @pytest.mark.parametrize(
        ("point", "expected_docs"),
        [
            (RIO_CUARTO, [STORM_SEVERE]),
            (CORDOBA, [STORM_CORDOBA]),
            (BUENOS_AIRES, [STORM_BUENOS_AIRES]),
            (USHUAIA, []),
        ],
    )
    async def test_location_keeps_only_alerts_whose_polygon_contains_the_point(
        self, clock: _Clock, point: tuple[float, float], expected_docs: list[str]
    ):
        with respx.mock(assert_all_called=False) as mock:
            mock.get(_FEED_URL).mock(return_value=_feed_response(*ALL_DOCS))
            for name in ALL_DOCS:
                _doc_route(mock, name)
            result = await get_smn_alertas(*point)

        assert result.available is True  # no alerts for this zone is a known answer
        assert result.alertas == [
            parse_cap_alert(_load(n)).alerta for n in expected_docs
        ]

    async def test_a_second_polygon_of_the_same_alert_also_matches(self, clock: _Clock):
        extra = "<polygon>-54.7,-68.5 -54.7,-68.1 -54.9,-68.1 -54.9,-68.5 -54.7,-68.5</polygon>"
        with respx.mock(assert_all_called=False) as mock:
            mock.get(_FEED_URL).mock(return_value=_feed_response(ZONDA))
            _doc_route(mock, ZONDA, _variant(ZONDA, ("</area>", extra + "</area>")))
            result = await get_smn_alertas(*USHUAIA)

        assert [a.tipo for a in result.alertas] == ["Viento Zonda"]

    async def test_the_response_does_not_expose_polygons(self, clock: _Clock):
        with respx.mock(assert_all_called=False) as mock:
            mock.get(_FEED_URL).mock(return_value=_feed_response(STORM_SEVERE))
            _doc_route(mock, STORM_SEVERE)
            result = await get_smn_alertas()

        assert set(result.alertas[0].model_dump()) == {
            "nivel",
            "tipo",
            "fecha_desde",
            "fecha_hasta",
            "descripcion",
            "severidad",
            "instruccion",
            "area",
        }

    async def test_expired_and_non_actual_alerts_are_dropped(self, clock: _Clock):
        expired_snow = _variant(
            SNOW_SEVERE,
            (
                "<expires>2026-10-06T20:59:59-03:00</expires>",
                "<expires>2026-10-06T11:59:59-03:00</expires>",
            ),
        )
        test_zonda = _variant(
            ZONDA, ("<status>Actual</status>", "<status>Test</status>")
        )
        with respx.mock(assert_all_called=False) as mock:
            mock.get(_FEED_URL).mock(
                return_value=_feed_response(STORM_SEVERE, SNOW_SEVERE, ZONDA)
            )
            _doc_route(mock, STORM_SEVERE)
            _doc_route(mock, SNOW_SEVERE, expired_snow)
            _doc_route(mock, ZONDA, test_zonda)
            result = await get_smn_alertas()

        assert result.available is True
        assert [a.tipo for a in result.alertas] == ["Tormentas"]

    async def test_future_alerts_are_kept(self, clock: _Clock):
        with respx.mock(assert_all_called=False) as mock:
            mock.get(_FEED_URL).mock(return_value=_feed_response(STORM_SEVERE))
            _doc_route(mock, STORM_SEVERE)
            result = await get_smn_alertas(*RIO_CUARTO)

        assert len(result.alertas) == 1
        starts = result.alertas[0].fecha_desde
        assert starts is not None and starts > clock.now

    async def test_an_alert_expires_between_refreshes_without_downloading_anything(
        self, clock: _Clock
    ):
        clock.now = datetime(
            2026, 10, 6, 20, 50, tzinfo=_AR
        )  # snow expires at 20:59:59
        with respx.mock(assert_all_called=False) as mock:
            feed = mock.get(_FEED_URL).mock(return_value=_feed_response(SNOW_SEVERE))
            doc = _doc_route(mock, SNOW_SEVERE)
            before = await get_smn_alertas()
            clock.advance(15 * 60)  # inside the TTL: no refresh
            after = await get_smn_alertas()

        assert len(before.alertas) == 1
        assert after.available is True and after.alertas == []
        assert (feed.call_count, doc.call_count) == (1, 1)

    async def test_within_the_ttl_nothing_is_downloaded_again(self, clock: _Clock):
        with respx.mock(assert_all_called=False) as mock:
            feed = mock.get(_FEED_URL).mock(return_value=_feed_response(*ALL_DOCS))
            docs = [_doc_route(mock, name) for name in ALL_DOCS]
            await get_smn_alertas()
            clock.advance(settings.cache_ttl_smn_alertas_seconds - 1)
            await get_smn_alertas(*RIO_CUARTO)

        assert feed.call_count == 1
        assert [route.call_count for route in docs] == [1] * 5

    async def test_refresh_downloads_only_new_documents_and_drops_the_ones_that_left(
        self, clock: _Clock
    ):
        with respx.mock(assert_all_called=False) as mock:
            feed = mock.get(_FEED_URL).mock(
                return_value=_feed_response(STORM_SEVERE, SNOW_SEVERE)
            )
            severe = _doc_route(mock, STORM_SEVERE)
            snow = _doc_route(mock, SNOW_SEVERE)
            zonda = _doc_route(mock, ZONDA)
            first = await get_smn_alertas()

            # The next read of the RSS: the snow alert left, a Zonda alert is new.
            feed.mock(return_value=_feed_response(STORM_SEVERE, ZONDA))
            clock.advance(settings.cache_ttl_smn_alertas_seconds + 1)
            second = await get_smn_alertas()

        assert [a.tipo for a in first.alertas] == ["Tormentas", "Nevadas"]
        assert [a.tipo for a in second.alertas] == ["Tormentas", "Viento Zonda"]
        assert feed.call_count == 2
        assert (severe.call_count, snow.call_count, zonda.call_count) == (1, 1, 1)

    async def test_expired_alerts_still_listed_are_not_downloaded_again(
        self, clock: _Clock
    ):
        expired = _variant(
            SNOW_SEVERE,
            (
                "<expires>2026-10-06T20:59:59-03:00</expires>",
                "<expires>2026-10-06T08:00:00-03:00</expires>",
            ),
        )
        with respx.mock(assert_all_called=False) as mock:
            mock.get(_FEED_URL).mock(return_value=_feed_response(SNOW_SEVERE))
            doc = _doc_route(mock, SNOW_SEVERE, expired)
            await get_smn_alertas()
            clock.advance(settings.cache_ttl_smn_alertas_seconds + 1)
            result = await get_smn_alertas()

        assert result.available is True and result.alertas == []
        assert doc.call_count == 1

    async def test_concurrent_requests_share_one_refresh(self, clock: _Clock):
        with respx.mock(assert_all_called=False) as mock:
            feed = mock.get(_FEED_URL).mock(return_value=_feed_response(*ALL_DOCS))
            docs = [_doc_route(mock, name) for name in ALL_DOCS]
            results = await asyncio.gather(*(get_smn_alertas() for _ in range(5)))

        assert all(r.available and len(r.alertas) == 5 for r in results)
        assert feed.call_count == 1
        assert [route.call_count for route in docs] == [1] * 5

    # -- the RSS cannot be read ------------------------------------------------

    async def test_feed_down_with_a_fresh_cache_serves_the_cache(self, clock: _Clock):
        with respx.mock(assert_all_called=False) as mock:
            feed = mock.get(_FEED_URL).mock(return_value=_feed_response(*ALL_DOCS))
            for name in ALL_DOCS:
                _doc_route(mock, name)
            await get_smn_alertas()

            feed.mock(return_value=httpx.Response(503))
            clock.advance(
                settings.cache_ttl_smn_alertas_seconds + 1
            )  # refresh due, cache still young
            result = await get_smn_alertas(*RIO_CUARTO)

        assert result.available is True
        assert [a.tipo for a in result.alertas] == ["Tormentas"]
        assert feed.call_count == 4  # one clean read, then a 503 asked three times

    async def test_feed_down_with_a_stale_cache_is_unavailable(self, clock: _Clock):
        with respx.mock(assert_all_called=False) as mock:
            feed = mock.get(_FEED_URL).mock(return_value=_feed_response(*ALL_DOCS))
            for name in ALL_DOCS:
                _doc_route(mock, name)
            await get_smn_alertas()

            feed.mock(side_effect=httpx.ConnectError("down"))
            clock.advance(settings.smn_cap_stale_max_seconds + 1)
            result = await get_smn_alertas(*RIO_CUARTO)

        assert result.available is False
        assert result.alertas == []

    async def test_feed_recovers_after_an_outage_without_downloading_known_documents(
        self, clock: _Clock
    ):
        with respx.mock(assert_all_called=False) as mock:
            feed = mock.get(_FEED_URL).mock(return_value=_feed_response(STORM_SEVERE))
            doc = _doc_route(mock, STORM_SEVERE)
            await get_smn_alertas()

            feed.mock(return_value=httpx.Response(503))
            clock.advance(settings.smn_cap_stale_max_seconds + 1)
            assert (await get_smn_alertas()).available is False

            feed.mock(return_value=_feed_response(STORM_SEVERE))
            clock.advance(61)  # past the retry interval
            result = await get_smn_alertas()

        assert result.available is True and len(result.alertas) == 1
        assert doc.call_count == 1

    @pytest.mark.parametrize(
        "failure",
        [
            lambda: httpx.Response(503),
            lambda: httpx.Response(404),
            lambda: httpx.Response(
                200, content=b"<html><body>maintenance</body></html>"
            ),
            lambda: httpx.Response(
                200,
                content=b"<!DOCTYPE html><html><head><title>RSS CAP SMN</title></head></html>",
                headers={"content-type": "text/html; charset=UTF-8"},
            ),
            lambda: httpx.Response(200, content=b"not xml at all"),
            lambda: httpx.Response(
                302, headers={"location": "https://elsewhere.example/"}
            ),
            lambda: httpx.TimeoutException("timeout"),
            lambda: httpx.ConnectError("refused"),
        ],
        ids=[
            "503",
            "404",
            "html",
            "html-browser-page",
            "garbage",
            "redirect",
            "timeout",
            "connect-error",
        ],
    )
    async def test_feed_failure_on_a_cold_cache_is_unavailable_not_empty(
        self, clock: _Clock, failure
    ):
        with respx.mock(assert_all_called=False) as mock:
            _mock_outcome(mock.get(_FEED_URL), failure())
            result = await get_smn_alertas(*RIO_CUARTO)

        assert result.available is False
        assert result.alertas == []

    async def test_oversized_feed_is_unavailable(
        self, clock: _Clock, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr(mod, "_FEED_MAX_BYTES", 200)
        with respx.mock(assert_all_called=False) as mock:
            mock.get(_FEED_URL).mock(return_value=_feed_response(*ALL_DOCS))
            result = await get_smn_alertas()

        assert result.available is False and result.alertas == []

    async def test_a_failed_refresh_is_retried_after_the_retry_interval_not_on_every_request(
        self, clock: _Clock
    ):
        with respx.mock(assert_all_called=False) as mock:
            feed = mock.get(_FEED_URL).mock(return_value=httpx.Response(503))
            await get_smn_alertas()
            await get_smn_alertas()
            assert feed.call_count == 3  # one refresh: a 503 is asked three times
            clock.advance(61)
            await get_smn_alertas()

        assert feed.call_count == 6

    async def test_repeated_failures_back_off_1_2_4_8_then_10_minutes(
        self, clock: _Clock
    ):
        start = clock.mono
        attempts: list[float] = []
        with respx.mock(assert_all_called=False) as mock:
            feed = mock.get(_FEED_URL).mock(return_value=httpx.Response(503))
            seen = 0
            for _ in range(0, 2200, 10):
                await get_smn_alertas()
                if feed.call_count != seen:
                    seen = feed.call_count
                    attempts.append(clock.mono - start)
                clock.advance(10)

        # 0 -> +60 -> +120 -> +240 -> +480 -> +600 (capped) -> ...
        assert attempts == [0, 60, 180, 420, 900, 1500, 2100]

    async def test_a_429_on_a_document_stops_the_rest_and_waits_out_the_window(
        self, clock: _Clock
    ):
        names = [f"CAP_synthetic_{i}.xml" for i in range(12)]
        refused = httpx.Response(
            429,
            content="Demasiadas solicitudes. Limite: 200 requests cada 10 minutos".encode(),
            headers={"content-type": "text/plain"},
        )
        with respx.mock(assert_all_called=False) as mock:
            feed = mock.get(_FEED_URL).mock(
                return_value=httpx.Response(
                    200, content=_rss(*[_url(name) for name in names])
                )
            )
            routes = [mock.get(_url(name)).mock(return_value=refused) for name in names]
            first = await get_smn_alertas()
            requested = sum(route.call_count for route in routes)

            clock.advance(61)  # the regular retry delay would be due by now
            await get_smn_alertas()
            feed_reads_after_a_minute = feed.call_count

            clock.advance(540)  # 601 s after the 429: the SMN window is over
            await get_smn_alertas()

        assert first.available is False and first.alertas == []
        assert 1 <= requested < len(names)  # the queued documents were not requested
        assert feed_reads_after_a_minute == 1
        assert feed.call_count == 2

    async def test_a_429_on_the_feed_waits_out_the_window(self, clock: _Clock):
        with respx.mock(assert_all_called=False) as mock:
            feed = mock.get(_FEED_URL).mock(return_value=httpx.Response(429))
            first = await get_smn_alertas()
            clock.advance(61)
            await get_smn_alertas()
            after_a_minute = feed.call_count
            clock.advance(540)
            await get_smn_alertas()

        assert first.available is False
        assert after_a_minute == 1
        assert feed.call_count == 2

    async def test_a_clean_refresh_resets_the_backoff(self, clock: _Clock):
        with respx.mock(assert_all_called=False) as mock:
            feed = mock.get(_FEED_URL).mock(return_value=httpx.Response(503))
            await get_smn_alertas()  # failure 1: next attempt in 60 s
            clock.advance(61)
            await get_smn_alertas()  # failure 2: next attempt in 120 s

            feed.mock(return_value=_feed_response(ZONDA))
            _doc_route(mock, ZONDA)
            clock.advance(121)
            ok = await get_smn_alertas()  # clean: back to the regular TTL

            feed.mock(return_value=httpx.Response(503))
            clock.advance(settings.cache_ttl_smn_alertas_seconds + 1)
            await get_smn_alertas()  # failure 1 again
            clock.advance(61)  # a first-failure delay is enough to retry
            reads_before = feed.call_count
            await get_smn_alertas()

        assert ok.available is True
        assert feed.call_count == reads_before + 3  # one refresh, a 503 asked three times

    async def test_uninitialised_http_client_is_unavailable_not_an_exception(
        self, clock: _Clock
    ):
        http_client_module._client = None
        result = await get_smn_alertas()
        assert result.available is False and result.alertas == []

    # -- a CAP document cannot be read ---------------------------------------------

    @pytest.mark.parametrize(
        "bad_response",
        [
            lambda: httpx.Response(500),
            lambda: httpx.Response(404),
            lambda: httpx.Response(
                200, content=b"<alert xmlns='urn:oasis:names:tc:emergency:cap:1.2'>"
            ),
            lambda: httpx.Response(200, content=b"<html>not cap</html>"),
            lambda: httpx.Response(200, content=b""),
            lambda: httpx.TimeoutException("timeout"),
        ],
        ids=["500", "404", "truncated", "html", "empty", "timeout"],
    )
    async def test_one_failed_document_makes_the_whole_response_unavailable(
        self, clock: _Clock, bad_response
    ):
        with respx.mock(assert_all_called=False) as mock:
            mock.get(_FEED_URL).mock(
                return_value=_feed_response(STORM_SEVERE, SNOW_SEVERE)
            )
            _doc_route(mock, STORM_SEVERE)
            _mock_outcome(mock.get(_url(SNOW_SEVERE)), bad_response())
            result = await get_smn_alertas(*RIO_CUARTO)

        assert result.available is False
        assert result.alertas == []

    async def test_running_out_of_time_never_cancels_a_download_in_flight(
        self, clock: _Clock, monkeypatch: pytest.MonkeyPatch
    ):
        # A cancelled request can stay stuck in the shared httpx pool for good: 40 of them
        # left the whole API without outgoing connections on 2026-12-23.
        monkeypatch.setattr(mod, "_DOCUMENTS_BUDGET_SECONDS", 0.2)
        monkeypatch.setattr(mod, "_MAX_CONCURRENT_DOCUMENTS", 1)
        cancelled = False

        async def slow(request: httpx.Request) -> httpx.Response:
            nonlocal cancelled
            try:
                await asyncio.sleep(0.4)
            except asyncio.CancelledError:
                cancelled = True
                raise
            return httpx.Response(200, content=_load(STORM_SEVERE))

        with respx.mock(assert_all_called=False) as mock:
            mock.get(_FEED_URL).mock(
                return_value=_feed_response(STORM_SEVERE, SNOW_SEVERE)
            )
            storm = mock.get(_url(STORM_SEVERE)).mock(side_effect=slow)
            snow = _doc_route(mock, SNOW_SEVERE)
            first = await get_smn_alertas()
            started_after_time_was_up = snow.call_count
            clock.advance(61)
            second = await get_smn_alertas()

        assert cancelled is False
        assert started_after_time_was_up == 0
        assert first.available is False and first.alertas == []
        assert second.available is True
        assert [a.tipo for a in second.alertas] == ["Tormentas", "Nevadas"]
        # The document that was in flight finished and stays cached.
        assert storm.call_count == 1
        assert snow.call_count == 1

    async def test_a_refresh_with_extra_passes_finishes_the_documents_the_first_one_left(
        self, clock: _Clock, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr(mod, "_DOCUMENTS_BUDGET_SECONDS", 0.2)
        monkeypatch.setattr(mod, "_MAX_CONCURRENT_DOCUMENTS", 1)

        async def slow(request: httpx.Request) -> httpx.Response:
            await asyncio.sleep(0.4)
            return httpx.Response(200, content=_load(STORM_SEVERE))

        with respx.mock(assert_all_called=False) as mock:
            mock.get(_FEED_URL).mock(
                return_value=_feed_response(STORM_SEVERE, SNOW_SEVERE)
            )
            storm = mock.get(_url(STORM_SEVERE)).mock(side_effect=slow)
            snow = _doc_route(mock, SNOW_SEVERE)
            result = await get_smn_alertas(passes=2)

        assert result.available is True
        assert [a.tipo for a in result.alertas] == ["Tormentas", "Nevadas"]
        assert storm.call_count == 1  # the second pass asks only for what is missing
        assert snow.call_count == 1

    async def test_extra_passes_stop_when_the_smn_says_too_many_requests(
        self, clock: _Clock
    ):
        with respx.mock(assert_all_called=False) as mock:
            mock.get(_FEED_URL).mock(return_value=_feed_response(ZONDA))
            doc = mock.get(_url(ZONDA)).mock(return_value=httpx.Response(429))
            result = await get_smn_alertas(passes=3)

        assert result.available is False
        assert doc.call_count == 1

    def test_the_alert_run_reads_the_feed_with_extra_passes(self):
        import inspect

        from app.services.alertas.avisos_smn import evaluar_avisos_smn

        default = inspect.signature(evaluar_avisos_smn).parameters["obtener_avisos"].default
        assert default is mod.get_smn_alertas_en_corrida

    # -- the index itself answers slowly ----------------------------------------------

    async def test_an_index_that_times_out_once_is_asked_again(self, clock: _Clock):
        with respx.mock(assert_all_called=False) as mock:
            feed = mock.get(_FEED_URL).mock(
                side_effect=[httpx.ReadTimeout("slow"), _feed_response(ZONDA)]
            )
            _doc_route(mock, ZONDA)
            result = await get_smn_alertas()

        assert result.available is True
        assert feed.call_count == 2

    async def test_an_index_that_times_out_twice_is_not_asked_a_third_time(
        self, clock: _Clock
    ):
        with respx.mock(assert_all_called=False) as mock:
            feed = mock.get(_FEED_URL).mock(side_effect=httpx.ReadTimeout("slow"))
            result = await get_smn_alertas()

        assert result.available is False
        assert feed.call_count == 2

    @pytest.mark.parametrize("status", [502, 503, 504])
    async def test_an_index_that_answers_a_server_error_once_is_asked_again(
        self, clock: _Clock, status: int
    ):
        with respx.mock(assert_all_called=False) as mock:
            feed = mock.get(_FEED_URL).mock(
                side_effect=[httpx.Response(status), _feed_response(ZONDA)]
            )
            _doc_route(mock, ZONDA)
            result = await get_smn_alertas()

        assert result.available is True
        assert [a.tipo for a in result.alertas] == ["Viento Zonda"]
        assert feed.call_count == 2

    async def test_an_index_that_answers_503_twice_is_read_on_the_third_request(
        self, clock: _Clock
    ):
        with respx.mock(assert_all_called=False) as mock:
            feed = mock.get(_FEED_URL).mock(
                side_effect=[
                    httpx.Response(503),
                    httpx.Response(503),
                    _feed_response(ZONDA),
                ]
            )
            _doc_route(mock, ZONDA)
            result = await get_smn_alertas()

        assert result.available is True
        assert feed.call_count == 3

    async def test_an_index_that_keeps_answering_503_stops_after_three_requests(
        self,
        clock: _Clock,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ):
        pauses: list[float] = []

        async def record(seconds: float) -> None:
            pauses.append(seconds)

        monkeypatch.setattr(mod, "_FEED_SERVER_ERROR_PAUSE_SECONDS", 5.0)
        monkeypatch.setattr(mod.asyncio, "sleep", record)
        with respx.mock(assert_all_called=False) as mock:
            feed = mock.get(_FEED_URL).mock(return_value=httpx.Response(503))
            with caplog.at_level(logging.INFO, logger="app.services.smn_alertas"):
                result = await get_smn_alertas()

        assert result.available is False and result.alertas == []
        assert feed.call_count == 3
        assert pauses == [5.0, 5.0]  # between requests, never after the last one
        assert caplog.text.count("asking again") == 2
        assert caplog.text.count("feed read failed") == 1

    async def test_a_429_after_a_503_is_not_asked_again(self, clock: _Clock):
        with respx.mock(assert_all_called=False) as mock:
            feed = mock.get(_FEED_URL).mock(
                side_effect=[httpx.Response(503), httpx.Response(429), _feed_response(ZONDA)]
            )
            result = await get_smn_alertas()

        assert result.available is False
        assert feed.call_count == 2

    async def test_the_next_refresh_retries_only_the_failed_document(
        self, clock: _Clock
    ):
        with respx.mock(assert_all_called=False) as mock:
            feed = mock.get(_FEED_URL).mock(
                return_value=_feed_response(STORM_SEVERE, SNOW_SEVERE)
            )
            severe = _doc_route(mock, STORM_SEVERE)
            snow = mock.get(_url(SNOW_SEVERE)).mock(
                side_effect=[
                    httpx.Response(500),
                    httpx.Response(200, content=_load(SNOW_SEVERE)),
                ]
            )
            first = await get_smn_alertas()
            immediately = (
                await get_smn_alertas()
            )  # inside the retry interval: nothing is requested
            requests_before_retry = (
                feed.call_count,
                severe.call_count,
                snow.call_count,
            )
            clock.advance(61)
            second = await get_smn_alertas()

        assert first.available is False and immediately.available is False
        assert requests_before_retry == (1, 1, 1)
        assert second.available is True
        assert [a.tipo for a in second.alertas] == ["Tormentas", "Nevadas"]
        assert (feed.call_count, severe.call_count, snow.call_count) == (2, 1, 2)

    async def test_a_document_over_the_byte_cap_counts_as_failed(
        self, clock: _Clock, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr(settings, "smn_cap_document_max_bytes", 1000)
        with respx.mock(assert_all_called=False) as mock:
            mock.get(_FEED_URL).mock(return_value=_feed_response(ZONDA))
            _doc_route(mock, ZONDA)  # 2.6 KB
            result = await get_smn_alertas()

        assert result.available is False and result.alertas == []

    async def test_a_parse_failure_is_logged_without_dumping_the_document(
        self, clock: _Clock, caplog: pytest.LogCaptureFixture
    ):
        secret = (
            b"<alert xmlns='urn:oasis:names:tc:emergency:cap:1.2'>"
            + b"SECRET-PAYLOAD " * 50
        )
        with respx.mock(assert_all_called=False) as mock:
            mock.get(_FEED_URL).mock(return_value=_feed_response(ZONDA))
            _doc_route(mock, ZONDA, secret)
            with caplog.at_level(logging.INFO, logger="app.services.smn_alertas"):
                await get_smn_alertas()

        assert ZONDA in caplog.text
        assert "SECRET-PAYLOAD" not in caplog.text

    async def test_a_rejected_feed_logs_what_the_server_sent(
        self, clock: _Clock, caplog: pytest.LogCaptureFixture
    ):
        body = b"<!DOCTYPE html>\n<html>" + b"x" * 200 + b"TAIL-MARKER"
        response = httpx.Response(
            200,
            content=body,
            headers={"content-type": "text/html", "cf-cache-status": "HIT"},
        )
        with respx.mock(assert_all_called=False) as mock:
            mock.get(_FEED_URL).mock(return_value=response)
            with caplog.at_level(logging.INFO, logger="app.services.smn_alertas"):
                result = await get_smn_alertas()

        lines = [
            r for r in caplog.records if "rejected feed response" in r.getMessage()
        ]
        assert [re.search(r"attempt (\d of \d)", r.getMessage())[1] for r in lines] == [
            "1 of 3",
            "2 of 3",
            "3 of 3",
        ]
        line = lines[0]
        message = line.getMessage()
        assert line.levelno == logging.WARNING
        assert "HTTP 200" in message
        assert "content-type='text/html'" in message
        assert "content-encoding='-'" in message
        assert "cf-cache-status='HIT'" in message
        assert f"{len(body)} bytes" in message
        assert "b'<!DOCTYPE html>\\n<html>xxx" in message
        assert "\n" not in message and "TAIL-MARKER" not in message
        assert "feed read failed: CapParseError" in caplog.text
        assert result.available is False

    @pytest.mark.parametrize(
        ("body", "expected"),
        [
            (
                (
                    b"<!DOCTYPE html><a href='https://www.smn.gob.ar/'>home</a>"
                    b'<a href="docs/a.xml">a</a> https://ssl.smn.gob.ar/feeds/CAP/b.xml'
                    b'<a href="docs/a.xml">again</a>'
                ),
                "3 found, first %s"
                % [
                    "docs/a.xml",
                    "https://ssl.smn.gob.ar/feeds/CAP/b.xml",
                    "https://www.smn.gob.ar/",
                ],
            ),
            (b"<!DOCTYPE html><title>RSS CAP SMN</title>", "0 found, first []"),
            (
                b"<!DOCTYPE html>"
                + b"".join(b'<a href="%d.xml">x</a>' % n for n in range(25)),
                "25 found, first %s" % [f"{n}.xml" for n in range(10)],
            ),
        ],
        ids=["xml-links-first", "no-links", "capped-at-ten"],
    )
    async def test_a_rejected_feed_logs_the_links_the_page_carries(
        self,
        clock: _Clock,
        caplog: pytest.LogCaptureFixture,
        body: bytes,
        expected: str,
    ):
        with respx.mock(assert_all_called=False) as mock:
            mock.get(_FEED_URL).mock(return_value=httpx.Response(200, content=body))
            with caplog.at_level(logging.INFO, logger="app.services.smn_alertas"):
                result = await get_smn_alertas()

        # Once per read: the retries get the same cached page.
        assert [
            r.getMessage()
            for r in caplog.records
            if "rejected feed links" in r.getMessage()
        ] == [f"smn_alertas: rejected feed links: {expected}"]
        assert result.available is False

    @pytest.mark.parametrize(
        "outcome",
        [httpx.Response(503, content=b"<!DOCTYPE html>"), httpx.ConnectError("boom")],
        ids=["http-503", "network"],
    )
    async def test_a_feed_that_never_arrived_logs_no_response_detail(
        self,
        clock: _Clock,
        caplog: pytest.LogCaptureFixture,
        outcome: httpx.Response | Exception,
    ):
        with respx.mock(assert_all_called=False) as mock:
            _mock_outcome(mock.get(_FEED_URL), outcome)
            with caplog.at_level(logging.INFO, logger="app.services.smn_alertas"):
                await get_smn_alertas()

        assert "feed read failed" in caplog.text
        assert "rejected feed response" not in caplog.text

    # -- the HTML page that means "no alerts" -----------------------------------------

    async def test_the_no_alerts_page_is_an_empty_feed(
        self, clock: _Clock, caplog: pytest.LogCaptureFixture
    ):
        with respx.mock(assert_all_called=False) as mock:
            feed = mock.get(_FEED_URL).mock(return_value=_no_alerts_page())
            with caplog.at_level(logging.INFO, logger="app.services.smn_alertas"):
                result = await get_smn_alertas()

        assert result.available is True and result.alertas == []
        assert feed.call_count == 1
        assert "rejected feed" not in caplog.text

    async def test_the_no_alerts_page_clears_the_alerts_read_before(
        self, clock: _Clock
    ):
        with respx.mock(assert_all_called=False) as mock:
            mock.get(_FEED_URL).mock(
                side_effect=[_feed_response(ZONDA), _no_alerts_page()]
            )
            _doc_route(mock, ZONDA)
            before = await get_smn_alertas()
            clock.advance(settings.cache_ttl_smn_alertas_seconds + 1)
            after = await get_smn_alertas()

        assert [a.tipo for a in before.alertas] == ["Viento Zonda"]
        assert after.available is True and after.alertas == []

    @pytest.mark.parametrize(
        "body",
        [
            _NO_ALERTS_BODY.replace(
                b"</body>", b'<a href="docs/a.xml">aviso</a></body>'
            ),
            _NO_ALERTS_BODY.replace(b"RSS CAP SMN</title>", b"Error</title>"),
            _NO_ALERTS_BODY.replace(b"No se han emitido", b"Se han emitido"),
        ],
        ids=["carries-a-link", "another-title", "another-sentence"],
    )
    async def test_an_html_page_that_only_looks_like_it_is_still_rejected(
        self, clock: _Clock, body: bytes
    ):
        with respx.mock(assert_all_called=False) as mock:
            mock.get(_FEED_URL).mock(return_value=_no_alerts_page(body))
            result = await get_smn_alertas()

        assert result.available is False

    # -- the HTML page that lists the alerts (seen on 2026-12-11) ------------------------

    async def test_the_html_page_with_alerts_is_read_from_its_document_links(
        self, clock: _Clock
    ):
        links = [
            _url(ZONDA),
            "/feeds/CAP/xml_generados/" + SNOW_SEVERE,  # relative to the feed origin
            _url(ZONDA),  # repeated
            "https://ssl.smn.gob.ar/CAP/estilo_ar.xsl",  # not a document
            "https://elsewhere.example/feeds/CAP/xml_generados/x.xml",  # foreign host
            "/feeds/CAP/../CAP/AR.php",  # climbs out of the documents folder
        ]
        body = _NO_ALERTS_BODY.replace(
            b"</body>",
            b"".join(b'<a href="%s">ver</a>' % link.encode() for link in links) + b"</body>",
        ).replace(b"No se han emitido", b"Se han emitido")
        with respx.mock(assert_all_called=False) as mock:
            feed = mock.get(_FEED_URL).mock(return_value=_no_alerts_page(body))
            _doc_route(mock, ZONDA)
            _doc_route(mock, SNOW_SEVERE)
            result = await get_smn_alertas()

        assert result.available is True
        assert len(result.alertas) == 2
        assert feed.call_count == 1

    def test_the_item_cap_covers_the_332_documents_seen_on_2026_12_12(self):
        assert mod._MAX_FEED_ITEMS >= 332

    # -- the index arrives but is not the feed: ask again at once ---------------------

    @pytest.mark.parametrize("html_answers", [1, 2], ids=["second", "third"])
    async def test_a_feed_that_answers_html_is_asked_again_at_once(
        self, clock: _Clock, html_answers: int
    ):
        with respx.mock(assert_all_called=False) as mock:
            feed = mock.get(_FEED_URL).mock(
                side_effect=[_html_page()] * html_answers + [_feed_response(ZONDA)]
            )
            _doc_route(mock, ZONDA)
            result = await get_smn_alertas()

        assert result.available is True
        assert [a.tipo for a in result.alertas] == ["Viento Zonda"]
        assert feed.call_count == html_answers + 1

    async def test_the_feed_is_asked_three_times_at_most_then_backs_off_as_before(
        self,
        clock: _Clock,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ):
        pauses: list[float] = []

        async def record(seconds: float) -> None:
            pauses.append(seconds)

        monkeypatch.setattr(mod, "_FEED_RETRY_PAUSE_SECONDS", 1.5)
        monkeypatch.setattr(mod.asyncio, "sleep", record)
        with respx.mock(assert_all_called=False) as mock:
            feed = mock.get(_FEED_URL).mock(return_value=_html_page())
            with caplog.at_level(logging.INFO, logger="app.services.smn_alertas"):
                result = await get_smn_alertas()
            first_refresh = feed.call_count
            await get_smn_alertas()  # inside the retry interval: nothing is requested
            inside_interval = feed.call_count
            clock.advance(61)  # one failed refresh, not three: the first delay applies
            await get_smn_alertas()

        assert result.available is False and result.alertas == []
        assert (first_refresh, inside_interval, feed.call_count) == (3, 3, 6)
        assert pauses == [1.5] * 4  # between attempts, never after the last one
        assert caplog.text.count("feed read failed") == 2  # one per refresh

    @pytest.mark.parametrize(
        "outcome",
        [
            httpx.Response(500),
            httpx.Response(429),
            httpx.Response(302, headers={"location": "https://elsewhere.example/"}),
        ],  # a timeout and a 502/503/504 are asked again: see test_an_index_that_times_out_*
        # and test_an_index_that_answers_*
        ids=["500", "429", "redirect"],
    )
    async def test_a_feed_that_never_arrived_is_not_asked_again(
        self, clock: _Clock, outcome: httpx.Response | Exception
    ):
        with respx.mock(assert_all_called=False) as mock:
            feed = mock.get(_FEED_URL)
            _mock_outcome(feed, outcome)
            await get_smn_alertas()

        assert feed.call_count == 1

    async def test_an_oversized_feed_is_not_asked_again(
        self, clock: _Clock, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr(mod, "_FEED_MAX_BYTES", 200)
        with respx.mock(assert_all_called=False) as mock:
            feed = mock.get(_FEED_URL).mock(return_value=_feed_response(*ALL_DOCS))
            await get_smn_alertas()

        assert feed.call_count == 1

    async def test_a_429_while_asking_again_stops_and_waits_out_the_window(
        self, clock: _Clock
    ):
        with respx.mock(assert_all_called=False) as mock:
            feed = mock.get(_FEED_URL).mock(
                side_effect=[_html_page(), httpx.Response(429), _html_page()]
            )
            await get_smn_alertas()
            clock.advance(61)
            await get_smn_alertas()

        assert feed.call_count == 2

    async def test_a_foreign_origin_guid_is_never_fetched_and_the_read_is_incomplete(
        self, clock: _Clock
    ):
        foreign = "http://169.254.169.254/latest/meta-data/"
        feed_body = _rss(_url(ZONDA), foreign)
        with respx.mock(assert_all_called=False) as mock:
            mock.get(_FEED_URL).mock(
                return_value=httpx.Response(200, content=feed_body)
            )
            _doc_route(mock, ZONDA)
            trap = mock.get(foreign).mock(
                return_value=httpx.Response(200, content=b"x")
            )
            result = await get_smn_alertas()

        assert trap.called is False
        assert result.available is False and result.alertas == []

    async def test_every_upstream_call_is_counted(
        self, clock: _Clock, monkeypatch: pytest.MonkeyPatch
    ):
        recorded: list[str] = []
        monkeypatch.setattr(mod.usage_counter, "record", recorded.append)
        with respx.mock(assert_all_called=False) as mock:
            mock.get(_FEED_URL).mock(return_value=_feed_response(ZONDA, SNOW_SEVERE))
            _doc_route(mock, ZONDA)
            _doc_route(mock, SNOW_SEVERE)
            await get_smn_alertas()

        assert recorded == ["smn_alertas"] * 3  # the RSS and two documents

    async def test_requests_do_not_look_like_a_browser(self, clock: _Clock):
        """The SMN answers browser User-Agents with an HTML page instead of the RSS."""
        with respx.mock(assert_all_called=False) as mock:
            feed = mock.get(_FEED_URL).mock(return_value=_feed_response(ZONDA))
            doc = _doc_route(mock, ZONDA)
            await get_smn_alertas()

        for route in (feed, doc):
            agent = route.calls.last.request.headers["user-agent"]
            assert agent.startswith("SkyPulse/")
            assert not agent.startswith("Mozilla")
        assert "rss" in feed.calls.last.request.headers["accept"]


# ---------------------------------------------------------------------------
# Quarantine: a document that downloads fine but is permanently unusable
# ---------------------------------------------------------------------------

BAD_DOC = "CAP_20261006090946_Bad_Document_alertas_alertas_1.xml"
_THRESHOLD = 3


def _without_polygon() -> bytes:
    xml = _load(ZONDA).decode("utf-8")
    return re.sub(r"<polygon>.*?</polygon>", "", xml).encode("utf-8")


# (label, body) — every one downloads with HTTP 200 but cannot be used.
_UNUSABLE_BODIES = [
    ("no-polygon", _without_polygon()),
    (
        "unreadable-date",
        _variant(
            ZONDA,
            (
                "<expires>2026-10-07T08:59:59-03:00</expires>",
                "<expires>mañana</expires>",
            ),
        ),
    ),
    ("missing-status", _variant(ZONDA, ("<status>Actual</status>", ""))),
    ("broken-xml", _load(ZONDA)[:300]),
    ("over-the-byte-cap", _load(ZONDA) + b"<!--" + b"x" * 70000 + b"-->"),
    ("dtd", b'<!DOCTYPE a [<!ENTITY x "y">]>' + _load(ZONDA)),
    ("not-utf-8", _load(ZONDA).decode("utf-8").encode("utf-16")),
]


async def _read_three_times(clock: _Clock) -> list:
    """Three refreshes in a row, each as soon as the backoff allows (0 s, 61 s, 182 s)."""
    results = [await get_smn_alertas()]
    clock.advance(61)  # after the first failure the retry is due in 60 s
    results.append(await get_smn_alertas())
    clock.advance(121)  # after the second, in 120 s
    results.append(await get_smn_alertas())
    return results


@pytest.mark.integration
class TestQuarantine:
    @pytest.mark.parametrize(
        "body", [b for _, b in _UNUSABLE_BODIES], ids=[i for i, _ in _UNUSABLE_BODIES]
    )
    async def test_a_permanently_unusable_document_is_quarantined_on_the_third_refresh(
        self, clock: _Clock, caplog: pytest.LogCaptureFixture, body: bytes
    ):
        with respx.mock(assert_all_called=False) as mock:
            feed = mock.get(_FEED_URL).mock(
                return_value=_feed_response(STORM_SEVERE, SNOW_SEVERE, BAD_DOC)
            )
            _doc_route(mock, STORM_SEVERE)
            _doc_route(mock, SNOW_SEVERE)
            bad = mock.get(_url(BAD_DOC)).mock(
                return_value=httpx.Response(200, content=body)
            )
            with caplog.at_level(logging.INFO, logger="app.services.smn_alertas"):
                first, second, third = await _read_three_times(clock)
                downloads_after_three = bad.call_count
                clock.advance(settings.cache_ttl_smn_alertas_seconds + 1)
                fourth = await get_smn_alertas()

        # Two refreshes inside the short window where the file may be half written.
        assert first.available is False and second.available is False
        # The third quarantines it: the feature is back with the good alerts.
        assert third.available is True
        assert [a.tipo for a in third.alertas] == ["Tormentas", "Nevadas"]
        # Never downloaded again while it stays listed.
        assert downloads_after_three == _THRESHOLD
        assert fourth.available is True and len(fourth.alertas) == 2
        assert bad.call_count == _THRESHOLD
        assert feed.call_count == 4
        # One warning when it enters quarantine, with the short guid and the attempts.
        entering = [
            r
            for r in caplog.records
            if r.levelno == logging.WARNING
            and "CAP_20261006090946_Bad" in r.getMessage()
        ]
        assert len(entering) == 1
        assert "quarantined after 3 content failures" in entering[0].getMessage()

    async def test_the_refresh_summary_reports_the_quarantine_count(
        self, clock: _Clock, caplog: pytest.LogCaptureFixture
    ):
        with respx.mock(assert_all_called=False) as mock:
            mock.get(_FEED_URL).mock(return_value=_feed_response(ZONDA, BAD_DOC))
            _doc_route(mock, ZONDA)
            mock.get(_url(BAD_DOC)).mock(
                return_value=httpx.Response(200, content=b"nope")
            )
            with caplog.at_level(logging.INFO, logger="app.services.smn_alertas"):
                await _read_three_times(clock)

        summaries = [
            r.getMessage() for r in caplog.records if "refresh " in r.getMessage()
        ]
        assert "1 quarantined" in summaries[-1] and "refresh complete" in summaries[-1]
        assert "0 quarantined" in summaries[0] and "refresh incomplete" in summaries[0]

    async def test_the_quarantine_never_logs_the_document_body(
        self, clock: _Clock, caplog: pytest.LogCaptureFixture
    ):
        secret = (
            b"<alert xmlns='urn:oasis:names:tc:emergency:cap:1.2'>" + b"SECRET " * 50
        )
        with respx.mock(assert_all_called=False) as mock:
            mock.get(_FEED_URL).mock(return_value=_feed_response(ZONDA))
            _doc_route(mock, ZONDA, secret)
            with caplog.at_level(logging.DEBUG, logger="app.services.smn_alertas"):
                await _read_three_times(clock)

        assert "SECRET" not in caplog.text

    async def test_the_threshold_is_configurable(
        self, clock: _Clock, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr(settings, "smn_cap_content_failures_before_skip", 1)
        with respx.mock(assert_all_called=False) as mock:
            mock.get(_FEED_URL).mock(return_value=_feed_response(ZONDA, BAD_DOC))
            _doc_route(mock, ZONDA)
            mock.get(_url(BAD_DOC)).mock(
                return_value=httpx.Response(200, content=b"nope")
            )
            result = await get_smn_alertas()

        assert result.available is True and len(result.alertas) == 1

    async def test_a_document_that_gets_fixed_before_the_threshold_comes_back(
        self, clock: _Clock
    ):
        with respx.mock(assert_all_called=False) as mock:
            mock.get(_FEED_URL).mock(return_value=_feed_response(STORM_SEVERE, BAD_DOC))
            _doc_route(mock, STORM_SEVERE)
            bad = mock.get(_url(BAD_DOC)).mock(
                side_effect=[
                    httpx.Response(200, content=b"half written"),
                    httpx.Response(200, content=b"half written"),
                    httpx.Response(200, content=_load(SNOW_SEVERE)),
                ]
            )
            first, second, third = await _read_three_times(clock)

        assert first.available is False and second.available is False
        assert third.available is True
        assert [a.tipo for a in third.alertas] == ["Tormentas", "Nevadas"]
        assert bad.call_count == 3
        assert mod._state.content_failures == {}  # success resets the counter

    async def test_a_guid_that_leaves_the_feed_is_forgotten_and_starts_from_zero(
        self, clock: _Clock
    ):
        with respx.mock(assert_all_called=False) as mock:
            feed = mock.get(_FEED_URL).mock(
                return_value=_feed_response(STORM_SEVERE, BAD_DOC)
            )
            _doc_route(mock, STORM_SEVERE)
            bad = mock.get(_url(BAD_DOC)).mock(
                return_value=httpx.Response(200, content=b"nope")
            )
            await _read_three_times(clock)
            assert list(mod._state.content_failures.values()) == [_THRESHOLD]

            feed.mock(return_value=_feed_response(STORM_SEVERE))
            clock.advance(settings.cache_ttl_smn_alertas_seconds + 1)
            await get_smn_alertas()
            forgotten = dict(mod._state.content_failures)

            feed.mock(return_value=_feed_response(STORM_SEVERE, BAD_DOC))
            clock.advance(settings.cache_ttl_smn_alertas_seconds + 1)
            back = await get_smn_alertas()

        assert forgotten == {}
        # Back in the feed it is a new alert: downloaded again, one failure, not quarantined.
        assert bad.call_count == _THRESHOLD + 1
        assert list(mod._state.content_failures.values()) == [1]
        assert back.available is False

    @pytest.mark.parametrize(
        "failure",
        [
            lambda: httpx.Response(500),
            lambda: httpx.Response(404),
            lambda: httpx.Response(429),
            lambda: httpx.Response(204),
            lambda: httpx.TimeoutException("timeout"),
            lambda: httpx.ConnectError("refused"),
        ],
        ids=["500", "404", "429", "204", "timeout", "connect-error"],
    )
    async def test_a_transient_failure_never_enters_quarantine(
        self, clock: _Clock, failure
    ):
        with respx.mock(assert_all_called=False) as mock:
            mock.get(_FEED_URL).mock(return_value=_feed_response(ZONDA, BAD_DOC))
            _doc_route(mock, ZONDA)
            bad = mock.get(_url(BAD_DOC))
            _mock_outcome(bad, failure())
            results = []
            for _ in range(2 * _THRESHOLD):
                results.append(await get_smn_alertas())
                clock.advance(601)  # past any backoff, including the 429 window
            requested_while_failing = bad.call_count

            _mock_outcome(bad, httpx.Response(200, content=_load(SNOW_SEVERE)))
            recovered = await get_smn_alertas()

        assert all(r.available is False for r in results)
        assert requested_while_failing == 2 * _THRESHOLD  # retried every time
        assert mod._state.content_failures == {}
        assert recovered.available is True
        assert [a.tipo for a in recovered.alertas] == ["Viento Zonda", "Nevadas"]

    async def test_a_transient_failure_neither_counts_nor_resets_content_failures(
        self, clock: _Clock
    ):
        with respx.mock(assert_all_called=False) as mock:
            mock.get(_FEED_URL).mock(return_value=_feed_response(ZONDA))
            bad = mock.get(_url(ZONDA)).mock(
                side_effect=[
                    httpx.Response(200, content=b"half written"),
                    httpx.Response(500),
                    httpx.Response(200, content=b"half written"),
                    httpx.Response(200, content=b"half written"),
                ]
            )
            seen = []
            for _ in range(3):
                await get_smn_alertas()
                seen.append(dict(mod._state.content_failures))
                clock.advance(601)
            last = await get_smn_alertas()

        assert [list(s.values()) for s in seen] == [[1], [1], [2]]
        assert bad.call_count == 4
        assert (
            last.available is True and last.alertas == []
        )  # quarantined: nothing to show

    async def test_a_quarantine_does_not_hide_another_transient_failure(
        self, clock: _Clock
    ):
        with respx.mock(assert_all_called=False) as mock:
            mock.get(_FEED_URL).mock(
                return_value=_feed_response(STORM_SEVERE, BAD_DOC, SNOW_SEVERE)
            )
            _doc_route(mock, STORM_SEVERE)
            bad = mock.get(_url(BAD_DOC)).mock(
                return_value=httpx.Response(200, content=b"nope")
            )
            snow = mock.get(_url(SNOW_SEVERE)).mock(return_value=httpx.Response(500))
            _, _, third = await _read_three_times(clock)
            # BAD_DOC is quarantined by now, but the snow document is still failing.
            quarantined = list(mod._state.content_failures.values())

            snow.mock(return_value=httpx.Response(200, content=_load(SNOW_SEVERE)))
            clock.advance(241)  # the backoff after three failures
            fixed = await get_smn_alertas()

        assert third.available is False and third.alertas == []
        assert quarantined == [_THRESHOLD]
        assert fixed.available is True
        assert [a.tipo for a in fixed.alertas] == ["Tormentas", "Nevadas"]
        assert bad.call_count == _THRESHOLD  # not requested again


# ---------------------------------------------------------------------------
# Documents kept in Upstash between cold starts (FRA-468, 2026-12-12)
# ---------------------------------------------------------------------------


class _FakeHashRedis:
    """The hash commands the SMN reader uses, in memory. `fail` makes every call raise."""

    def __init__(self, fail: bool = False) -> None:
        self.hashes: dict[str, dict[str, str]] = {}
        self.fail = fail
        self.calls: list[str] = []

    def _check(self, command: str) -> None:
        self.calls.append(command)
        if self.fail:
            raise UpstashUnavailableError("down")

    async def hmget(self, key: str, *fields: str) -> list[str | None]:
        self._check("HMGET")
        stored = self.hashes.get(key, {})
        return [stored.get(f) for f in fields]

    async def hset(self, key: str, mapping: dict[str, str]) -> int:
        self._check("HSET")
        self.hashes.setdefault(key, {}).update(mapping)
        return len(mapping)

    async def hkeys(self, key: str) -> list[str]:
        self._check("HKEYS")
        return list(self.hashes.get(key, {}))

    async def hdel(self, key: str, *fields: str) -> int:
        self._check("HDEL")
        stored = self.hashes.get(key, {})
        return sum(stored.pop(f, None) is not None for f in fields)

    async def expire(self, key: str, seconds: int) -> None:
        self._check("EXPIRE")


@pytest.fixture
def stored(monkeypatch: pytest.MonkeyPatch) -> _FakeHashRedis:
    fake = _FakeHashRedis()
    monkeypatch.setattr(mod, "get_redis", lambda: fake)
    return fake


class TestPersistedDocuments:
    async def test_after_a_restart_the_documents_read_before_are_not_downloaded_again(
        self, clock: _Clock, stored: _FakeHashRedis
    ):
        with respx.mock(assert_all_called=False) as mock:
            mock.get(_FEED_URL).mock(return_value=_feed_response(ZONDA))
            doc = _doc_route(mock, ZONDA)
            first = await get_smn_alertas()
            mod.reset_cache()  # a cold start: nothing in memory
            second = await get_smn_alertas()

        assert first.available is True and second.available is True
        assert [a.tipo for a in second.alertas] == ["Viento Zonda"]
        assert doc.call_count == 1

    async def test_a_document_no_longer_listed_leaves_upstash(
        self, clock: _Clock, stored: _FakeHashRedis
    ):
        with respx.mock(assert_all_called=False) as mock:
            mock.get(_FEED_URL).mock(
                side_effect=[_feed_response(ZONDA), _feed_response(SNOW_SEVERE)]
            )
            _doc_route(mock, ZONDA)
            _doc_route(mock, SNOW_SEVERE)
            await get_smn_alertas()
            clock.advance(settings.cache_ttl_smn_alertas_seconds + 1)
            await get_smn_alertas()

        (saved,) = stored.hashes.values()
        assert list(saved) == [_url(SNOW_SEVERE)]

    async def test_a_stored_document_that_does_not_parse_is_downloaded_again(
        self, clock: _Clock, stored: _FakeHashRedis
    ):
        stored.hashes[mod._STORED_DOCUMENTS_KEY] = {_url(ZONDA): "<not cap/>"}
        with respx.mock(assert_all_called=False) as mock:
            mock.get(_FEED_URL).mock(return_value=_feed_response(ZONDA))
            doc = _doc_route(mock, ZONDA)
            result = await get_smn_alertas()

        assert result.available is True
        assert doc.call_count == 1
        assert stored.hashes[mod._STORED_DOCUMENTS_KEY][_url(ZONDA)].startswith("<?xml")

    async def test_with_upstash_down_the_documents_are_downloaded_as_before(
        self, clock: _Clock, monkeypatch: pytest.MonkeyPatch
    ):
        monkeypatch.setattr(mod, "get_redis", lambda: _FakeHashRedis(fail=True))
        with respx.mock(assert_all_called=False) as mock:
            mock.get(_FEED_URL).mock(return_value=_feed_response(ZONDA))
            doc = _doc_route(mock, ZONDA)
            result = await get_smn_alertas()

        assert result.available is True
        assert doc.call_count == 1

    async def test_nothing_new_to_keep_means_no_writes(
        self, clock: _Clock, stored: _FakeHashRedis
    ):
        with respx.mock(assert_all_called=False) as mock:
            mock.get(_FEED_URL).mock(return_value=_feed_response(ZONDA))
            _doc_route(mock, ZONDA)
            await get_smn_alertas()
            mod.reset_cache()
            stored.calls.clear()
            await get_smn_alertas()

        assert stored.calls == ["HMGET"]


# ---------------------------------------------------------------------------
# One alert, published once per zone (FRA-472, A1: 274 listed, 37 distinct on 2026-12-12)
# ---------------------------------------------------------------------------

_ONSET = "<onset>2026-10-07T09:00:00-03:00</onset>"
_EXPIRES = "<expires>2026-10-07T20:59:59-03:00</expires>"


def _copy(*replacements: tuple[str, str]) -> bytes:
    return _variant(STORM_CORDOBA, *replacements)


async def _read_copies(bodies: list[bytes], point: tuple[float, float] | None = CORDOBA):
    names = [f"CAP_20261006090946_Copia_alertas_alertas_{i}.xml" for i in range(len(bodies))]
    with respx.mock(assert_all_called=False) as mock:
        mock.get(_FEED_URL).mock(return_value=_feed_response(*names))
        for name, body in zip(names, bodies):
            _doc_route(mock, name, body)
        return await (get_smn_alertas(*point) if point else get_smn_alertas())


class TestDuplicateAlerts:
    async def test_identical_copies_are_one_alert(self, clock: _Clock):
        result = await _read_copies([_copy(), _copy()])
        assert len(result.alertas) == 1

    async def test_copies_without_a_point_are_one_alert_too(self, clock: _Clock):
        result = await _read_copies([_copy()] * 12, point=None)
        assert len(result.alertas) == 1

    async def test_copies_one_second_apart_are_one_alert_with_the_earliest_start(
        self, clock: _Clock
    ):
        late = _copy((_ONSET, "<onset>2026-10-07T09:00:01-03:00</onset>"))
        result = await _read_copies([late, _copy()])
        (alert,) = result.alertas
        assert alert.fecha_desde == datetime(2026, 10, 7, 9, 0, 0, tzinfo=_AR)

    @pytest.mark.parametrize(
        "different",
        [
            _copy(("<description>El ", "<description>Otro texto. El ")),
            _copy(("<severity>Moderate</severity>", "<severity>Severe</severity>")),
            _copy((_EXPIRES, "<expires>2026-10-07T21:10:00-03:00</expires>")),
            _copy((_ONSET, "<onset>2026-10-07T09:05:00-03:00</onset>")),
            _copy(("<event>Tormentas</event>", "<event>Lluvias</event>")),
        ],
        ids=["description", "level", "end", "start", "type"],
    )
    async def test_alerts_that_differ_stay_separate(self, clock: _Clock, different: bytes):
        result = await _read_copies([_copy(), different])
        assert len(result.alertas) == 2

    async def test_the_order_of_first_appearance_is_kept(self, clock: _Clock):
        other = _copy(("<event>Tormentas</event>", "<event>Lluvias</event>"))
        result = await _read_copies([_copy(), other, _copy()])
        assert [a.tipo for a in result.alertas] == ["Tormentas", "Lluvias"]

    async def test_merged_copies_join_their_areas_without_repeating_anything(
        self, clock: _Clock
    ):
        def with_area(name: str, code: str) -> bytes:
            return _copy(
                (
                    "<areaDesc></areaDesc>",
                    f"<areaDesc>{name}</areaDesc><geocode><valueName>SAME</valueName>"
                    f"<value>{code}</value></geocode>",
                )
            )

        result = await _read_copies(
            [with_area("Capital", "X1"), with_area("Colon", "X2"), with_area("Capital", "X1")]
        )
        (alert,) = result.alertas
        assert alert.area is not None
        assert alert.area.descripcion == "Capital; Colon"
        assert [(c.nombre, c.valor) for c in alert.area.codigos] == [("SAME", "X1"), ("SAME", "X2")]

    async def test_a_copy_without_area_does_not_erase_the_one_that_has_it(
        self, clock: _Clock
    ):
        with_area = _copy(("<areaDesc></areaDesc>", "<areaDesc>Capital</areaDesc>"))
        result = await _read_copies([_copy(), with_area])
        (alert,) = result.alertas
        assert alert.area is not None and alert.area.descripcion == "Capital"


# ---------------------------------------------------------------------------
# A new batch that arrives incomplete (429) keeps the last complete one
# ---------------------------------------------------------------------------


class TestIncompleteNewBatch:
    _REFUSED = httpx.Response(429, headers={"retry-after": "120", "cf-cache-status": "MISS"})

    async def _read_complete_then_refused(self, mock: respx.MockRouter, clock: _Clock):
        """A clean read of the storm, then a new batch where only the Zonda document arrives."""
        feed = mock.get(_FEED_URL).mock(return_value=_feed_response(STORM_SEVERE))
        _doc_route(mock, STORM_SEVERE)
        await get_smn_alertas()

        feed.mock(return_value=_feed_response(ZONDA, STORM_CORDOBA))
        _doc_route(mock, ZONDA)
        refused = mock.get(_url(STORM_CORDOBA)).mock(return_value=self._REFUSED)
        clock.advance(settings.cache_ttl_smn_alertas_seconds + 1)
        return feed, refused, await get_smn_alertas()

    async def test_serves_the_last_complete_batch_plus_what_arrived(self, clock: _Clock):
        with respx.mock(assert_all_called=False) as mock:
            await self._read_complete_then_refused(mock, clock)
            result = await get_smn_alertas()
            peeked = mod.peek_smn_alertas()

        assert result.available is True
        assert sorted(a.tipo for a in result.alertas) == ["Tormentas", "Viento Zonda"]
        assert peeked.alertas == result.alertas

    async def test_the_last_complete_batch_expires_counting_from_its_read(self, clock: _Clock):
        with respx.mock(assert_all_called=False) as mock:
            feed, _, _ = await self._read_complete_then_refused(mock, clock)
            feed.mock(return_value=httpx.Response(503))
            clock.advance(601)  # past the 429 window; a failed read must not renew the age
            still = await get_smn_alertas()
            clock.advance(
                settings.smn_cap_stale_max_seconds - settings.cache_ttl_smn_alertas_seconds - 601
            )
            expired = await get_smn_alertas()

        assert still.available is True
        assert expired.available is False and expired.alertas == []

    async def test_a_complete_new_batch_replaces_the_old_one(self, clock: _Clock):
        with respx.mock(assert_all_called=False) as mock:
            _, refused, _ = await self._read_complete_then_refused(mock, clock)
            refused.mock(return_value=httpx.Response(200, content=_load(STORM_CORDOBA)))
            clock.advance(601)
            result = await get_smn_alertas(*RIO_CUARTO)
            everything = await get_smn_alertas()

        assert result.available is True and result.alertas == []  # the old storm is gone
        assert sorted(a.tipo for a in everything.alertas) == ["Tormentas", "Viento Zonda"]

    async def test_a_429_logs_the_response_headers_once(
        self, clock: _Clock, caplog: pytest.LogCaptureFixture
    ):
        names = [f"CAP_synthetic_{i}.xml" for i in range(12)]
        with respx.mock(assert_all_called=False) as mock:
            mock.get(_FEED_URL).mock(return_value=_feed_response(*names))
            for name in names:
                mock.get(_url(name)).mock(return_value=self._REFUSED)
            await get_smn_alertas()

        refusals = [r.getMessage() for r in caplog.records if "429" in r.getMessage()]
        assert len(refusals) == 1
        assert "retry-after='120'" in refusals[0] and "cf-cache-status='MISS'" in refusals[0]
