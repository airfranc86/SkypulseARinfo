"""How much of the traffic Sentry traces, and the name each kind of traffic carries.

Sentry bills spans. The volume and the quota behind these numbers (30 days to 2026-12-30): about 82,000 spans a month
with everything traced, against the 5,000,000 of the free Developer plan.
"""
from __future__ import annotations

import os
from typing import Any

# The alert job (QStash) is not a user read: it takes tens of seconds and its traces carry hundreds of spans.
ALERT_JOB_PATH = "/api/alertas/evaluar"
ALERT_JOB_SAMPLE_RATE = 0.1
# La precarga de cachés (QStash, cada 5 minutos) también es un trabajo: mismo muestreo y misma etiqueta.
PRECARGA_JOB_PATH = "/api/precarga/ejecutar"
_JOB_PATHS = frozenset({ALERT_JOB_PATH, PRECARGA_JOB_PATH})
# UptimeRobot and Render ask these all day. Traced, they would be most of the requests and pull every percentile down.
_HEALTH_PATHS = frozenset({"/health", "/healthz"})
_DEFAULT_SAMPLE_RATE = 1.0


def _configured_rate() -> float:
    """`SENTRY_TRACES_SAMPLE_RATE` (0 to 1) to lower the rate without a deploy of code; anything else is ignored."""
    try:
        rate = float(os.getenv("SENTRY_TRACES_SAMPLE_RATE", ""))
    except ValueError:
        return _DEFAULT_SAMPLE_RATE
    return rate if 0.0 <= rate <= 1.0 else _DEFAULT_SAMPLE_RATE


def traces_sampler(sampling_context: dict[str, Any]) -> float:
    """The sample rate of one transaction. A sampling decision sent by the caller is ignored on purpose."""
    path = (sampling_context.get("asgi_scope") or {}).get("path", "")
    if path in _HEALTH_PATHS:
        return 0.0
    if path in _JOB_PATHS:
        return ALERT_JOB_SAMPLE_RATE
    return _configured_rate()


def traffic_kind(path: str) -> str:
    return "job" if path in _JOB_PATHS else "user"
