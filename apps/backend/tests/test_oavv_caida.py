"""OAVV stops answering: the last complete read survives its 6 hours and the retries space out."""
from __future__ import annotations

import logging

import httpx
import pytest
import respx

import app.services.oavv as oavv
from app.core.refresco import refrescando
from tests.test_oavv_sin_datos import _ALL_IDS, _GRAY_PNG, _RED_PNG, _FakeClock, _route

pytestmark = pytest.mark.swr

HOUR = 3600
_DOWN = {i: httpx.ConnectTimeout("") for i in _ALL_IDS}


@pytest.fixture
def clock(monkeypatch):
    fake = _FakeClock()
    monkeypatch.setattr(oavv, "_now", fake)
    return fake


async def _ask(responses, *, horizon: float | None = None):
    """One request (or warmup run) with OAVV answering `responses`; returns the answer and the downloads made."""
    with respx.mock(assert_all_called=False) as mock:
        _route(mock, responses)
        if horizon is None:
            answer = await oavv.get_volcanes()
        else:
            with refrescando(horizon):
                answer = await oavv.get_volcanes()
        if oavv._refresh_task is not None:
            await oavv._refresh_task
        return answer, mock.calls.call_count


async def test_the_complete_copy_survives_failed_refreshes_for_six_hours(clock):
    start = clock.now
    await _ask({2: httpx.Response(200, content=_RED_PNG)})

    for hours in (2.1, 2.2, 3, 5.9):
        clock.now = start + hours * HOUR
        answer, _ = await _ask(_DOWN)
        assert (answer.available, answer.total, answer.has_active_alert) == (True, 10, True), hours


async def test_the_copy_is_not_served_past_six_hours(clock):
    start = clock.now
    await _ask({})
    clock.now = start + 5.9 * HOUR
    await _ask(_DOWN)

    clock.now = start + 6 * HOUR + 1
    answer, _ = await _ask(_DOWN)

    assert (answer.available, answer.total) == (False, 0)
    assert oavv.peek_volcanes().total == 0


async def test_a_failed_download_takes_the_saved_level_and_the_others_stay_new(clock):
    await _ask({})
    clock.now += 2 * HOUR + 1

    await _ask({2: httpx.ConnectError("down"), 3: httpx.Response(200, content=_RED_PNG)})
    answer, _ = await _ask({})

    levels = {v.id: v.alert_level for v in answer.volcanes}
    assert (levels[2], levels[3], answer.available) == ("verde", "rojo", True)


async def test_an_unreadable_image_is_not_filled_from_the_copy(clock):
    await _ask({})
    clock.now += 2 * HOUR + 1

    answer, _ = await _ask({2: httpx.Response(200, content=_GRAY_PNG)}, horizon=90)

    # The preemptive renewal keeps the complete copy while it is valid; once expired, the new read counts.
    clock.now += HOUR
    answer, _ = await _ask({2: httpx.Response(200, content=_GRAY_PNG)}, horizon=90)
    assert {v.id: v.alert_level for v in answer.volcanes}[2] == "sin_datos"


async def test_retries_space_out_while_nothing_answers(clock):
    start = clock.now
    runs_that_asked = []
    for minute in range(0, 61, 5):  # the warmup job, every 5 minutes
        clock.now = start + minute * 60
        _, downloads = await _ask(_DOWN, horizon=90)
        if downloads:
            runs_that_asked.append(minute)

    assert runs_that_asked == [0, 5, 10, 20, 35, 50]


async def test_recovery_resets_the_spacing(clock):
    for _ in range(4):
        await _ask(_DOWN, horizon=90)
        clock.now += 900

    answer, downloads = await _ask({})
    assert (answer.available, downloads) == (True, 10)

    clock.now += 7 * HOUR
    await _ask(_DOWN)
    clock.now += oavv.PARTIAL_CACHE_TTL_SECONDS + 1
    _, downloads = await _ask(_DOWN, horizon=90)
    assert downloads == 10


async def test_the_log_names_the_error(clock, caplog):
    with caplog.at_level(logging.WARNING, logger="app.services.oavv"):
        await _ask(_DOWN)

    assert "ConnectTimeout" in caplog.text
