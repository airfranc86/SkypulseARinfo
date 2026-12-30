"""Whether a response waited for an external source or was answered from cache.

The request middleware calls `start()`, every cache lookup calls `record()` (or wraps its fetch in `tracked_fetch`)
and the middleware reads `status()` at the end. It exists to split the latency of each endpoint into the two cases.

- ``hit``: every lookup was answered without waiting for an external source.
- ``miss``: every lookup waited (its own fetch or another request's).
- ``partial``: some of each.
- ``none``: the request made no cache lookup.

Outside a request (jobs, scripts, tests) nothing is started and every call is a no-op.
"""
from __future__ import annotations

from contextvars import ContextVar, Token
from dataclasses import dataclass
from typing import Awaitable, Callable, TypeVar

T = TypeVar("T")


@dataclass
class _Tally:
    hits: int = 0
    misses: int = 0


_current: ContextVar[_Tally | None] = ContextVar("cache_status", default=None)


def start() -> Token:
    """Start counting for this request. The tally is shared with the tasks created from this context."""
    return _current.set(_Tally())


def reset(token: Token) -> None:
    _current.reset(token)


def record(hit: bool) -> None:
    """Count one lookup: `hit=True` if it did not wait for an external source."""
    tally = _current.get()
    if tally is None:
        return
    if hit:
        tally.hits += 1
    else:
        tally.misses += 1


def status() -> str:
    tally = _current.get()
    if tally is None or not (tally.hits or tally.misses):
        return "none"
    if not tally.misses:
        return "hit"
    return "partial" if tally.hits else "miss"


async def tracked_fetch(fetch: Callable[[], Awaitable[T]], *, not_attempted: type[BaseException]) -> T:
    """Run the fetch of a missed key and count it.

    A fetch may look up other keys itself (a value derived from several series). In that case those lookups are what
    count: the outer one waited only if one of them did. A fetch that raises `not_attempted` asked nobody.
    """
    parent = _current.get()
    if parent is None:
        return await fetch()
    inner = _Tally()
    token = _current.set(inner)
    attempted = True
    try:
        return await fetch()
    except not_attempted:
        attempted = False
        raise
    finally:
        _current.reset(token)
        if inner.hits or inner.misses:
            parent.hits += inner.hits
            parent.misses += inner.misses
        elif attempted:
            parent.misses += 1
