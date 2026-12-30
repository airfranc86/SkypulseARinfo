"""One total deadline for the requests that depend on external sources.

A route stops WAITING at the deadline; it never cancels the work. A cancelled download can stay stuck in the shared
httpx pool (it happened on 2026-12-23 and left the API without outgoing connections), so a late task keeps running,
ends by its own HTTP timeout and fills its cache for the next request. That also takes the retries off the request
path: they go on in the background.

The number of tasks left behind is bounded by the per-client rate limits and by each source's single-flight cache.
"""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, TypeVar

from fastapi import HTTPException, Response

from app.core.config import settings

logger = logging.getLogger(__name__)

T = TypeVar("T")

MISSING_HEADER = "X-Missing-Sources"
_RETRY_AFTER_SECONDS = 2

# Strong references: asyncio only keeps weak ones, and a task nobody holds may be collected mid-run.
_background: set[asyncio.Task] = set()


class SourceTimeout(Exception):
    """A source did not answer within the deadline of the request and there is no cached copy of it."""

    def __init__(self, source: str) -> None:
        super().__init__(f"{source} did not answer in time")
        self.source = source


@dataclass
class Gathered:
    """`values[name]` is the result, the cached copy, or the exception. `missing` names the sources with no data."""

    values: dict[str, Any] = field(default_factory=dict)
    missing: list[str] = field(default_factory=list)


def _finished(task: asyncio.Task) -> None:
    _background.discard(task)
    if not task.cancelled():
        task.exception()  # retrieved: nobody may be waiting for this task any more


async def gather_within(
    seconds: float,
    sources: Mapping[str, Awaitable[Any]],
    *,
    fallbacks: Mapping[str, Callable[[], Any]] | None = None,
) -> Gathered:
    """Run `sources` in parallel and answer after at most `seconds`, with whatever arrived.

    A late source is replaced by `fallbacks[name]()` (a read of what the cache already has, no network); when that
    gives None it is a `SourceTimeout`. A source that failed keeps its exception. Both count as missing, and so
    does a source that answered None.
    """
    tasks = {name: asyncio.ensure_future(work) for name, work in sources.items()}
    for task in tasks.values():
        _background.add(task)
        task.add_done_callback(_finished)
    if tasks:
        await asyncio.wait(tasks.values(), timeout=seconds)

    gathered = Gathered()
    for name, task in tasks.items():
        if task.done():
            error = asyncio.CancelledError() if task.cancelled() else task.exception()
            value = error if error is not None else task.result()
        else:
            fallback = (fallbacks or {}).get(name)
            value = fallback() if fallback is not None else None
            logger.warning("deadline_exceeded source=%s seconds=%.1f cached_copy=%s", name, seconds, value is not None)
            if value is None:
                value = SourceTimeout(name)
        gathered.values[name] = value
        if value is None or isinstance(value, BaseException):
            gathered.missing.append(name)
    return gathered


def unavailable(detail: str, *sources: str) -> HTTPException:
    """The 503 of a route that has nothing to serve without `sources`."""
    return HTTPException(
        status_code=503,
        detail=detail,
        headers={MISSING_HEADER: ",".join(sources), "Retry-After": str(_RETRY_AFTER_SECONDS)},
    )


def mark_missing(response: Response, sources: list[str]) -> None:
    if sources:
        response.headers[MISSING_HEADER] = ",".join(sources)


async def within(
    name: str,
    work: Awaitable[T],
    *,
    detail: str,
    fallback: Callable[[], T | None] | None = None,
) -> T:
    """A route with one source: its result, or the cached copy, or a 503 `detail` once the deadline passes.

    An error of `work` propagates unchanged, so each route keeps its own error handling.
    """
    gathered = await gather_within(
        settings.request_deadline_seconds,
        {name: work},
        fallbacks={name: fallback} if fallback is not None else None,
    )
    value = gathered.values[name]
    if isinstance(value, SourceTimeout):
        raise unavailable(detail, name)
    if isinstance(value, BaseException):
        raise value
    return value


async def drain() -> None:
    """Wait for the work left behind. Tests only."""
    while _background:
        await asyncio.gather(*list(_background), return_exceptions=True)
