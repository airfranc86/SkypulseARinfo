"""Refresco anticipado de cachés, para la precarga programada.

Dentro de ``refrescando(horizonte)``, una entrada de caché a la que le quedan menos de ``horizonte`` segundos se vuelve
a pedir como si ya hubiera vencido. Afuera (todo pedido de una persona) nada cambia: la entrada vigente se sirve igual,
también mientras la precarga la está renovando. Es un ``ContextVar``: lo heredan las tareas que crea la precarga y no lo
ve ningún otro pedido.
"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

_horizonte: ContextVar[float | None] = ContextVar("skypulse_horizonte_de_refresco", default=None)


def horizonte_de_refresco() -> float | None:
    """Segundos de anticipación del refresco en curso, o ``None`` si no hay uno."""
    return _horizonte.get()


@contextmanager
def refrescando(horizonte: float) -> Iterator[None]:
    token = _horizonte.set(horizonte)
    try:
        yield
    finally:
        _horizonte.reset(token)
