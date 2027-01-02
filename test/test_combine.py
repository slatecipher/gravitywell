from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime

import httpx2
import pytest

from gravitywell import AsyncPiHole, PiHole, PiHoleAuth, acombine_stats, combine_stats
from gravitywell.models import CombinedStats

PRIMARY_URL = "http://primary.lan"
SECONDARY_URL = "https://192.168.1.3:8443"
PASSWORD = "app-password"
# conftest.py's `route` fixture.
type Route = Callable[[Mapping[str, object]], httpx2.MockTransport]
# The middles of three 10-minute slots, as FTL aligns them.
SLOT = 1795539900
SLOTS = (SLOT, SLOT + 600, SLOT + 1200)
PATHS = [
    "/api/stats/summary",
    "/api/history",
    "/api/stats/top_clients",
    "/api/dns/blocking",
    "/api/info/messages/count",
    "/api/info/version",
    "/api/info/ftl",
]


def version(local: str, remote: str) -> dict[str, object]:
    return {"local": {"branch": "master", "version": local, "hash": "64441ed6"}, "remote": {"version": remote}}


def bodies(
    *,
    total: int = 100,
    blocked: int = 10,
    active: int | None = None,
    clients: Sequence[str] = ("192.168.1.50",),
    slots: Mapping[int, tuple[int, int]] | None = None,
    blocking: str = "enabled",
    ftl: str = "v6.3",
) -> dict[str, object]:
    """A Pi-hole's answers, by path. `slots` maps a slot to (total, blocked)."""
    history = slots or {SLOT: (total, blocked)}
    return {
        "/api/stats/summary": {
            "queries": {
                "total": total,
                "blocked": blocked,
                "percent_blocked": 100 * blocked / total,
                "unique_domains": 15,
                "forwarded": total - blocked - 5,
                "cached": 5,
                "frequency": 0.5,
                "types": {},
                "status": {},
                "replies": {},
            },
            "clients": {"active": len(clients) if active is None else active, "total": 9},
            "gravity": {"domains_being_blocked": 81677, "last_update": 1795533826},
            "took": 0.0002,
        },
        "/api/history": {
            "history": [
                {"timestamp": slot, "total": slot_total, "cached": 0, "blocked": slot_blocked, "forwarded": 0}
                for slot, (slot_total, slot_blocked) in history.items()
            ],
            "took": 0.0003,
        },
        "/api/stats/top_clients": {
            "clients": [{"name": "", "ip": ip, "count": 1} for ip in clients],
            "total_queries": total,
            "blocked_queries": blocked,
            "took": 0.0001,
        },
        "/api/dns/blocking": {"blocking": blocking, "timer": None, "overrides": [], "allowances": [], "took": 0.0001},
        "/api/info/messages/count": {"count": 2, "took": 0.0001},
        "/api/info/version": {
            "version": {
                "core": version("v6.1", "v6.1"),
                "web": version("v6.2", "v6.2"),
                "ftl": version("v6.3", ftl),
            },
            "took": 0.0003,
        },
        "/api/info/ftl": {
            "ftl": {
                "database": {
                    "gravity": 81677,
                    "antigravity": 0,
                    "groups": 1,
                    "lists": 1,
                    "clients": 0,
                    "domains": {"allowed": {"total": 0, "enabled": 0}, "denied": {"total": 0, "enabled": 0}},
                    "regex": {"allowed": {"total": 0, "enabled": 0}, "denied": {"total": 0, "enabled": 0}},
                },
                "privacy_level": 0,
                "clients": {"total": 9, "active": 1},
                "pid": 187,
                "uptime": 925.3,
                "%mem": 0.3,
                "%cpu": 0.1,
                "allow_destructive": True,
            },
            "took": 0.0001,
        },
    }


def pi_hole(url: str, transport: httpx2.MockTransport) -> PiHole:
    return PiHole(url, auth=PiHoleAuth(PASSWORD), transport=transport)


def combine(route: Route, *answers: Mapping[str, object]) -> CombinedStats:
    urls = (PRIMARY_URL, SECONDARY_URL, "http://third.lan")
    apis = [pi_hole(url, route(body)) for url, body in zip(urls, answers, strict=False)]
    try:
        return combine_stats(*apis)
    finally:
        for api in apis:
            api.close()


def down(request: httpx2.Request) -> httpx2.Response:
    raise httpx2.ConnectError("Connection refused", request=request)


def failing(request: httpx2.Request) -> httpx2.Response:
    return httpx2.Response(500, json={"error": {"key": "server_error", "message": "Oops", "hint": None}})


def test_the_queries_add_up_and_the_share_blocked_comes_from_the_sums(route: Route) -> None:
    stats = combine(route, bodies(total=100, blocked=50), bodies(total=300, blocked=0))

    queries = stats.queries
    assert (queries.total, queries.blocked, queries.forwarded, queries.cached) == (400, 50, 340, 10)
    # Not 25.0, the average of 50% and 0%.
    assert queries.percent_blocked == 12.5
    assert queries.frequency == 1.0


def test_a_device_that_uses_both_counts_once_and_each_pi_hole_s_loopback_counts_for_it(route: Route) -> None:
    stats = combine(
        route,
        bodies(clients=["192.168.1.50", "192.168.1.51", "127.0.0.1"]),
        # FTL sends IP addresses, but anything else still counts once.
        bodies(clients=["192.168.1.50", "fe80::1", "127.0.0.1", "::1", "not-an-ip"]),
    )

    assert stats.active_clients == 7


def test_active_clients_are_unknown_when_a_pi_hole_hides_its_clients(route: Route) -> None:
    stats = combine(route, bodies(), bodies(active=3, clients=[]))

    assert stats.active_clients is None


def test_the_history_adds_up_slot_by_slot_oldest_first(route: Route) -> None:
    stats = combine(
        route,
        bodies(slots={SLOTS[1]: (20, 2), SLOTS[0]: (10, 1)}),
        bodies(slots={SLOTS[1]: (5, 5), SLOTS[2]: (7, 0)}),
    )

    assert [(slot.timestamp, slot.total, slot.blocked) for slot in stats.history] == [
        (datetime.fromtimestamp(SLOTS[0], tz=UTC), 10, 1),
        (datetime.fromtimestamp(SLOTS[1], tz=UTC), 25, 7),
        (datetime.fromtimestamp(SLOTS[2], tz=UTC), 7, 0),
    ]


def test_blocking_is_on_only_if_every_pi_hole_that_answered_blocks(route: Route) -> None:
    assert combine(route, bodies(), bodies()).blocking
    assert not combine(route, bodies(), bodies(blocking="disabled")).blocking


def test_each_pi_hole_keeps_what_doesn_t_add_up(route: Route) -> None:
    stats = combine(route, bodies(total=100), bodies(total=300, ftl="v6.4"))

    primary, secondary = stats.piholes
    assert (primary.host, secondary.host) == ("primary.lan", "192.168.1.3")
    assert (primary.name, secondary.name) == ("primary.lan", "192.168.1.3")
    assert (primary.summary.queries.total, secondary.summary.queries.total) == (100, 300)
    assert (primary.messages, primary.ftl_uptime_ms, primary.blocking.blocking) == (2, 925.3, "enabled")
    assert primary.updates == []
    assert [(update.component, update.installed, update.available) for update in secondary.updates] == [
        ("ftl", "v6.3", "v6.4")
    ]


def test_a_pi_hole_that_doesn_t_answer_is_left_out_and_said_why_without_its_url(route: Route) -> None:
    with (
        pi_hole(PRIMARY_URL, route(bodies(total=100))) as primary,
        pi_hole(SECONDARY_URL, httpx2.MockTransport(down)) as secondary,
        pi_hole("http://third.lan", httpx2.MockTransport(failing)) as third,
    ):
        stats = combine_stats(primary, secondary, third)

    assert stats.queries.total == 100
    assert [pihole.host for pihole in stats.piholes] == ["primary.lan"]
    assert [(failure.host, failure.error) for failure in stats.failed] == [
        ("192.168.1.3", "It couldn't be reached (ConnectError)."),
        ("third.lan", "It answered with an error (500)."),
    ]


def test_a_client_s_name_says_which_pi_hole_is_which(route: Route) -> None:
    with (
        PiHole(PRIMARY_URL, auth=PiHoleAuth(PASSWORD), name="upstairs", transport=route(bodies())) as one,
        PiHole(SECONDARY_URL, auth=PiHoleAuth(PASSWORD), name="garage", transport=httpx2.MockTransport(down)) as two,
    ):
        stats = combine_stats(one, two)

    assert [(pihole.name, pihole.host) for pihole in stats.piholes] == [("upstairs", "primary.lan")]
    assert [(failure.name, failure.host) for failure in stats.failed] == [("garage", "192.168.1.3")]


def test_when_no_pi_hole_answers_the_first_one_s_error_is_raised() -> None:
    with (
        pi_hole(PRIMARY_URL, httpx2.MockTransport(failing)) as primary,
        pi_hole(SECONDARY_URL, httpx2.MockTransport(down)) as secondary,
        pytest.raises(httpx2.HTTPStatusError),
    ):
        combine_stats(primary, secondary)


@pytest.mark.anyio
async def test_at_least_one_pi_hole_is_needed() -> None:
    with pytest.raises(ValueError, match="at least one Pi-hole"):
        combine_stats()
    with pytest.raises(ValueError, match="at least one Pi-hole"):
        await acombine_stats()


def test_it_only_reads(route: Route, sent: list[httpx2.Request]) -> None:
    combine(route, bodies())

    assert [(request.method, request.url.path) for request in sent] == [("GET", path) for path in PATHS]
    assert sent[2].url.params["count"] == "10000"


@pytest.mark.anyio
async def test_async_combines_the_same_way(route: Route) -> None:
    async with (
        AsyncPiHole(PRIMARY_URL, auth=PiHoleAuth(PASSWORD), transport=route(bodies(total=100, blocked=50))) as one,
        AsyncPiHole(SECONDARY_URL, auth=PiHoleAuth(PASSWORD), transport=httpx2.MockTransport(down)) as two,
        AsyncPiHole("http://third.lan", auth=PiHoleAuth(PASSWORD), transport=route(bodies(total=300))) as three,
    ):
        stats = await acombine_stats(one, two, three)

    assert (stats.queries.total, stats.queries.percent_blocked) == (400, 15.0)
    assert [pihole.host for pihole in stats.piholes] == ["primary.lan", "third.lan"]
    assert [failure.host for failure in stats.failed] == ["192.168.1.3"]
