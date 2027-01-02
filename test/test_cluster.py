import json
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import httpx2
import pytest
from clientx import ArgumentError
from clientx.tools import list_tools

from gravitywell import AsyncPiHole, PiHole, PiHoleAuth

BASE_URL = "https://pi.hole"
PASSWORD = "web-password"
OTHER_PASSWORD = "other-password"
PIN = "aKG1khSEO0G+KcSunqhLo3cVFCTGSH81QfvtIH8h13s="
# conftest.py's `serve` fixture.
type Serve = Callable[[object], httpx2.MockTransport]


def peer(name: str, url: str, *, is_self: bool = False, error: str | None = None) -> dict[str, object]:
    return {
        "url": url,
        "name": name,
        "id": "",
        "version": "v7.0" if name else "",
        "reachable": error is None,
        "self": is_self,
        "resolving": error is None,
        "last_seen": None if error else 1798866304.3,
        "error": error,
    }


# Pi-hole sends no `pin` until clustering runs, and empty names for none.
OUTSIDE = {
    "cluster": {
        "enabled": False,
        "running": False,
        "leader": "",
        "dhcp_owner": "",
        "last_round": None,
        "node": {"name": "one", "version": "v7.0", "resolving": True, "quorum": True},
        "peers": [],
    },
    "took": 0.001,
}
INSIDE = {
    "cluster": {
        "enabled": True,
        "running": True,
        "leader": "one",
        "dhcp_owner": "",
        "last_round": 1798866305.0,
        "node": {"name": "one", "version": "v7.0", "pin": PIN, "resolving": True, "quorum": False},
        "peers": [
            peer("one", "https://192.168.1.2", is_self=True),
            peer("", "https://192.168.1.3", error="Could not connect to server"),
        ],
    },
    "took": 0.001,
}


def test_status_reads_the_cluster_and_each_member(serve: Serve, sent: list[httpx2.Request]) -> None:
    with PiHole(BASE_URL, auth=PiHoleAuth(PASSWORD), transport=serve(INSIDE)) as api:
        cluster = api.cluster.status().cluster

    assert (cluster.running, cluster.leader, cluster.dhcp_owner, cluster.node.pin) == (True, "one", None, PIN)
    one, two = cluster.peers
    assert (one.is_self, one.name, one.reachable, one.error) == (True, "one", True, None)
    assert one.last_seen == datetime.fromtimestamp(1798866304.3, UTC)
    assert (two.is_self, two.name, two.version, two.last_seen) == (False, None, None, None)
    assert two.error == "Could not connect to server"
    assert [request.url.path for request in sent] == ["/api/cluster/status"]


def test_status_outside_a_cluster_has_no_pin_or_members(serve: Serve) -> None:
    with PiHole(BASE_URL, auth=PiHoleAuth(PASSWORD), transport=serve(OUTSIDE)) as api:
        cluster = api.cluster.status().cluster

    assert (cluster.enabled, cluster.leader, cluster.node.pin, cluster.peers) == (False, None, None, [])


def test_discover_reads_the_nodes_and_the_url_to_join(serve: Serve, sent: list[httpx2.Request]) -> None:
    nodes = [
        {"address": "192.168.1.2", "port": 443, "url": "https://192.168.1.2:443"},
        {"address": "192.168.1.3", "port": 0, "url": None},
    ]
    with PiHole(BASE_URL, auth=PiHoleAuth(PASSWORD), transport=serve({"nodes": nodes, "took": 1.5})) as api:
        found = api.cluster.discover().nodes

    assert [(node.address, node.url) for node in found] == [
        ("192.168.1.2", "https://192.168.1.2:443"),
        ("192.168.1.3", None),
    ]
    assert sent[0].url.path == "/api/cluster/discover"


def cluster_answers(sent: list[httpx2.Request], status: dict[str, Any] = OUTSIDE) -> httpx2.MockTransport:
    """Answer as a Pi-hole does to each change, and record the requests."""
    config = {"cluster": {"members": ["https://192.168.1.2"], "enabled": True}}
    bodies: dict[str, object] = {
        "/api/auth": {"session": {"sid": "sid-1"}, "took": 0.003},
        "/api/cluster/status": status,
        "/api/cluster/join": {"joined": True, "took": 0.8},
        "/api/cluster/leave": {"leaving": True, "restarting": True, "took": 0.001},
        "/api/config": {"config": config, "took": 0.02},
    }

    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path != "/api/auth":
            sent.append(request)
        return httpx2.Response(200, json=bodies[request.url.path])

    return httpx2.MockTransport(handler)


def changes(sent: list[httpx2.Request]) -> list[tuple[str, str, object]]:
    return [(r.method, r.url.path, json.loads(r.content)) for r in sent if r.method != "GET"]


CREATED = ("PATCH", "/api/config", {"config": {"cluster": {"members": ["https://192.168.1.2"], "enabled": True}}})
JOINED = (
    "POST",
    "/api/cluster/join",
    {
        "url": "https://192.168.1.2",
        "password": OTHER_PASSWORD,
        "pin": PIN,
        "totp": "123456",
        "self": "https://192.168.1.3",
    },
)
LEFT = ("POST", "/api/cluster/leave", {})


def test_create_join_and_leave_send_one_change_each(sent: list[httpx2.Request]) -> None:
    with PiHole(BASE_URL, auth=PiHoleAuth(PASSWORD), transport=cluster_answers(sent)) as api:
        api.cluster.create("https://192.168.1.2")
        api.cluster.join(
            "https://192.168.1.2",
            OTHER_PASSWORD,
            # As `gravitywell trust` prints it.
            pin=f"sha256/{PIN}",
            totp="123456",
            own_url="https://192.168.1.3",
        )
        api.cluster.join("https://192.168.1.2", OTHER_PASSWORD)
        left = api.cluster.leave()

    plain = ("POST", "/api/cluster/join", {"url": "https://192.168.1.2", "password": OTHER_PASSWORD})
    assert changes(sent) == [CREATED, JOINED, plain, LEFT]
    assert (left.restarting, left.peers_told) == (True, None)


@pytest.mark.anyio
async def test_async_cluster_methods_send_the_same_requests(sent: list[httpx2.Request]) -> None:
    async with AsyncPiHole(BASE_URL, auth=PiHoleAuth(PASSWORD), transport=cluster_answers(sent)) as api:
        assert (await api.cluster.status()).cluster.node.name == "one"
        await api.cluster.create("https://192.168.1.2")
        await api.cluster.join(
            "https://192.168.1.2", OTHER_PASSWORD, pin=PIN, totp="123456", own_url="https://192.168.1.3"
        )
        assert (await api.cluster.leave()).restarting

    assert changes(sent) == [CREATED, JOINED, LEFT]


def test_create_refuses_to_replace_the_members_of_a_cluster(sent: list[httpx2.Request]) -> None:
    with (
        PiHole(BASE_URL, auth=PiHoleAuth(PASSWORD), transport=cluster_answers(sent, INSIDE)) as api,
        pytest.raises(ArgumentError, match="in a cluster already"),
    ):
        api.cluster.create("https://192.168.1.2")

    assert changes(sent) == []


def test_join_never_sends_the_password_over_plain_http(sent: list[httpx2.Request]) -> None:
    with (
        PiHole("http://pi.hole", auth=PiHoleAuth(PASSWORD), transport=cluster_answers(sent)) as api,
        pytest.raises(ArgumentError, match="https://"),
    ):
        api.cluster.join("https://192.168.1.2", OTHER_PASSWORD, pin=PIN)

    assert changes(sent) == []


def test_only_reading_the_cluster_is_an_ai_tool() -> None:
    tools = [tool for tool in list_tools(PiHole(BASE_URL, auth=PiHoleAuth(PASSWORD))) if "cluster" in tool.name]

    assert {tool.name: tool.read_only for tool in tools} == {"cluster_status": True, "cluster_discover": True}
