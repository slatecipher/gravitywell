"""Combine several Pi-holes' statistics: `combine_stats` and `acombine_stats`.

A network with several Pi-holes, each a DNS server its devices may use, has its
activity split between them. These add up what can be added up, and count
what can't, such as active clients, by what they count:

    with PiHole(url1, auth=auth1) as one, PiHole(url2, auth=auth2) as two:
        stats = combine_stats(one, two)
    print(stats.queries.percent_blocked, stats.active_clients)
"""

import ipaddress
from dataclasses import dataclass
from datetime import datetime

import anyio
import httpx2

from gravitywell._client import AsyncPiHole, PiHole
from gravitywell._resources.insights import component_updates
from gravitywell.models import (
    ActivityResponse,
    ActivitySlot,
    BlockingResponse,
    CombinedQueries,
    CombinedStats,
    FtlInfoResponse,
    MessageCountResponse,
    PiHoleFailure,
    PiHoleStats,
    SummaryResponse,
    TopClientsResponse,
    VersionResponse,
)

# More clients than a network has, so the top list holds every active one.
_MAX_CLIENTS = 10_000
_NO_PI_HOLES = "Pass at least one Pi-hole."

# A Pi-hole's name and host.
type _Id = tuple[str, str]


@dataclass(frozen=True)
class _Replies:
    """One Pi-hole's answers, as `_fetch` and `_afetch` gather them."""

    summary: SummaryResponse
    history: ActivityResponse
    clients: TopClientsResponse
    blocking: BlockingResponse
    messages: MessageCountResponse
    versions: VersionResponse
    ftl: FtlInfoResponse


def _host(api: PiHole | AsyncPiHole) -> str:
    return api.base_url.host


def reason(error: httpx2.HTTPError) -> str:
    """Say what went wrong, in words fit for a model: never with the URL.

    It ends a sentence about the Pi-hole: "It answered with an error (401)."
    """
    if isinstance(error, httpx2.HTTPStatusError):
        return f"answered with an error ({error.response.status_code})"
    return f"couldn't be reached ({type(error).__name__})"


def _failure(api: PiHole | AsyncPiHole, error: httpx2.HTTPError) -> PiHoleFailure:
    return PiHoleFailure(name=api.name, host=_host(api), error=f"It {reason(error)}.")


def _fetch(api: PiHole) -> _Replies:
    return _Replies(
        api.stats.summary(),
        api.history.activity(),
        api.stats.top_clients(count=_MAX_CLIENTS),
        api.dns.blocking(),
        api.info.message_count(),
        api.info.version(),
        api.info.ftl(),
    )


async def _afetch(api: AsyncPiHole) -> _Replies:
    return _Replies(
        await api.stats.summary(),
        await api.history.activity(),
        await api.stats.top_clients(count=_MAX_CLIENTS),
        await api.dns.blocking(),
        await api.info.message_count(),
        await api.info.version(),
        await api.info.ftl(),
    )


def _client_key(host: str, ip: str) -> tuple[str, str]:
    """Key a client by its IP address, and a loopback one by its Pi-hole too.

    Each Pi-hole's own `127.0.0.1` is a different machine.
    """
    try:
        loopback = ipaddress.ip_address(ip).is_loopback
    except ValueError:
        loopback = False
    return (host if loopback else "", ip)


def _active_clients(answered: list[tuple[_Id, _Replies]]) -> int | None:
    """Count the distinct clients, or `None` if a Pi-hole hides its clients.

    A privacy level that hides clients empties the top list, though the
    summary still counts them.
    """
    if any(replies.summary.clients.active and not replies.clients.clients for _, replies in answered):
        return None
    return len({_client_key(host, client.ip) for (_, host), replies in answered for client in replies.clients.clients})


def _history(answered: list[tuple[_Id, _Replies]]) -> list[ActivitySlot]:
    """Add up the slots by time: FTL aligns its 10-minute slots to the clock."""
    slots: dict[datetime, ActivitySlot] = {}
    for _, replies in answered:
        for slot in replies.history.history:
            known = slots.get(slot.timestamp)
            slots[slot.timestamp] = (
                slot
                if known is None
                else ActivitySlot(
                    timestamp=slot.timestamp,
                    total=known.total + slot.total,
                    cached=known.cached + slot.cached,
                    blocked=known.blocked + slot.blocked,
                    forwarded=known.forwarded + slot.forwarded,
                )
            )
    return [slots[timestamp] for timestamp in sorted(slots)]


def _queries(answered: list[tuple[_Id, _Replies]]) -> CombinedQueries:
    summaries = [replies.summary.queries for _, replies in answered]
    total = sum(queries.total for queries in summaries)
    blocked = sum(queries.blocked for queries in summaries)
    return CombinedQueries(
        total=total,
        blocked=blocked,
        percent_blocked=100 * blocked / total if total else 0.0,
        forwarded=sum(queries.forwarded for queries in summaries),
        cached=sum(queries.cached for queries in summaries),
        frequency=sum(queries.frequency for queries in summaries),
    )


def _combine(
    apis: tuple[PiHole, ...] | tuple[AsyncPiHole, ...], results: list[_Replies | httpx2.HTTPError]
) -> CombinedStats:
    """Combine the Pi-holes' replies, or raise the first error if none came."""
    answered = [
        ((api.name, _host(api)), result)
        for api, result in zip(apis, results, strict=True)
        if isinstance(result, _Replies)
    ]
    if not answered:
        raise next(result for result in results if isinstance(result, httpx2.HTTPError))
    return CombinedStats(
        queries=_queries(answered),
        active_clients=_active_clients(answered),
        history=_history(answered),
        blocking=all(replies.blocking.blocking == "enabled" for _, replies in answered),
        piholes=[
            PiHoleStats(
                name=name,
                host=host,
                summary=replies.summary,
                blocking=replies.blocking,
                messages=replies.messages.count,
                updates=component_updates(replies.versions),
                ftl_uptime_ms=replies.ftl.ftl.uptime,
            )
            for (name, host), replies in answered
        ],
        failed=[
            _failure(api, result)
            for api, result in zip(apis, results, strict=True)
            if isinstance(result, httpx2.HTTPError)
        ],
    )


def combine_stats(*apis: PiHole) -> CombinedStats:
    """Combine several Pi-holes' statistics of the last 24 hours as one's.

    It adds up the queries, their history slot by slot, and their rates, and
    works out the share blocked from the sums. It counts active clients by IP
    address across the Pi-holes, so a device that uses both counts once, and
    keeps what doesn't add up for each Pi-hole: its summary, blocking status,
    messages, updates and FTL uptime. A Pi-hole that doesn't answer is left out,
    and listed in `failed`; each takes 7 requests.

    Args:
        *apis: The Pi-holes, at least one. They're only read.

    Returns:
        The combined statistics, and each Pi-hole's own.

    Raises:
        httpx2.HTTPError: The first Pi-hole's error, if none answered.
        ValueError: If no Pi-hole is given.
    """
    if not apis:
        raise ValueError(_NO_PI_HOLES)
    results: list[_Replies | httpx2.HTTPError] = []
    for api in apis:
        try:
            results.append(_fetch(api))
        except httpx2.HTTPError as error:
            results.append(error)
    return _combine(apis, results)


async def acombine_stats(*apis: AsyncPiHole) -> CombinedStats:
    """Combine several Pi-holes' statistics: `combine_stats`, async.

    It asks the Pi-holes at the same time.

    Args:
        *apis: The Pi-holes, at least one. They're only read.

    Returns:
        The combined statistics, and each Pi-hole's own.

    Raises:
        httpx2.HTTPError: The first Pi-hole's error, if none answered.
        ValueError: If no Pi-hole is given.
    """
    if not apis:
        raise ValueError(_NO_PI_HOLES)
    results: list[_Replies | httpx2.HTTPError | None] = [None] * len(apis)

    async def fetch(index: int, api: AsyncPiHole) -> None:
        try:
            results[index] = await _afetch(api)
        except httpx2.HTTPError as error:
            results[index] = error

    async with anyio.create_task_group() as group:
        for index, api in enumerate(apis):
            group.start_soon(fetch, index, api)
    return _combine(apis, [result for result in results if result is not None])
