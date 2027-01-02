import json
from collections.abc import Callable
from typing import Any

import httpx2
import pytest
from clientx import ArgumentError
from clientx.tools import list_tools

from gravitywell import AsyncPiHole, PiHole, PiHoleAuth

BASE_URL = "http://pi.hole"
PASSWORD = "app-password"
# conftest.py's `serve` fixture.
type Serve = Callable[[object], httpx2.MockTransport]
# Pi-hole leaves `name` out of a group's override.
BLOCKING_BODY = {
    "overrides": [
        {"client": "192.168.1.50", "blocking": False, "timer": None, "name": "laptop"},
        {"group": "Kids", "blocking": True, "timer": 60.5},
    ],
    "allowances": [{"client": "192.168.1.50", "domain": "example.com", "timer": 29.5, "name": None}],
    "blocking": "disabled",
    "timer": 299.5,
    "took": 0.0001,
}


def test_blocking_gets_dns_blocking_and_reads_the_status_and_timer(serve: Serve, sent: list[httpx2.Request]) -> None:
    with PiHole(BASE_URL, auth=PiHoleAuth(PASSWORD), transport=serve(BLOCKING_BODY)) as api:
        status = api.dns.blocking()

    assert (status.blocking, status.timer) == ("disabled", 299.5)
    [request] = sent
    assert (request.method, request.url.path) == ("GET", "/api/dns/blocking")


@pytest.mark.anyio
async def test_async_blocking_gets_dns_blocking_and_reads_the_status_and_timer(
    serve: Serve, sent: list[httpx2.Request]
) -> None:
    async with AsyncPiHole(BASE_URL, auth=PiHoleAuth(PASSWORD), transport=serve(BLOCKING_BODY)) as api:
        status = await api.dns.blocking()

    assert (status.blocking, status.timer) == ("disabled", 299.5)
    [request] = sent
    assert (request.method, request.url.path) == ("GET", "/api/dns/blocking")


def test_blocking_reads_the_overrides_and_allowances(serve: Serve) -> None:
    with PiHole(BASE_URL, auth=PiHoleAuth(PASSWORD), transport=serve(BLOCKING_BODY)) as api:
        status = api.dns.blocking()

    client, group = status.overrides
    assert (client.client, client.group, client.name, client.blocking, client.timer) == (
        "192.168.1.50",
        None,
        "laptop",
        False,
        None,
    )
    assert (group.client, group.group, group.name, group.blocking, group.timer) == (None, "Kids", None, True, 60.5)
    [allowed] = status.allowances
    assert (allowed.client, allowed.name, allowed.domain, allowed.timer) == ("192.168.1.50", None, "example.com", 29.5)


def test_blocking_reads_failure_which_ftl_sends_though_its_spec_says_failed(serve: Serve) -> None:
    body = {"blocking": "failure", "timer": None, "overrides": [], "allowances": [], "took": 0.0001}

    with PiHole(BASE_URL, auth=PiHoleAuth(PASSWORD), transport=serve(body)) as api:
        assert api.dns.blocking().blocking == "failure"


# A scope that's `None` is left out: Pi-hole refuses `"client": null`. It takes
# a `null` timer as none.
CHANGES: list[tuple[str, dict[str, Any], dict[str, Any]]] = [
    ("set_blocking", {"blocking": False, "timer": 300}, {"blocking": False, "timer": 300}),
    ("set_blocking", {"blocking": True}, {"blocking": True, "timer": None}),
    ("set_blocking", {"blocking": True, "client": None, "group": None}, {"blocking": True, "timer": None}),
    (
        "set_blocking",
        {"blocking": False, "timer": 300, "client": "192.168.1.50"},
        {"blocking": False, "timer": 300, "client": "192.168.1.50"},
    ),
    ("set_blocking", {"blocking": False, "group": "Kids"}, {"blocking": False, "timer": None, "group": "Kids"}),
    ("reset_blocking", {"client": "192.168.1.50"}, {"blocking": None, "client": "192.168.1.50"}),
    ("reset_blocking", {"group": "Kids"}, {"blocking": None, "group": "Kids"}),
    (
        "allow_domain",
        {"domain": "example.com", "client": "192.168.1.50", "timer": 600},
        {"blocking": False, "timer": 600, "client": "192.168.1.50", "domain": "example.com"},
    ),
    (
        "cancel_allowed_domain",
        {"domain": "example.com", "client": "192.168.1.50"},
        {"blocking": None, "client": "192.168.1.50", "domain": "example.com"},
    ),
]


@pytest.mark.parametrize(("method", "arguments", "sent_body"), CHANGES)
def test_changing_blocking_posts_only_what_was_given(
    method: str, arguments: dict[str, Any], sent_body: dict[str, Any], serve: Serve, sent: list[httpx2.Request]
) -> None:
    with PiHole(BASE_URL, auth=PiHoleAuth(PASSWORD), transport=serve(BLOCKING_BODY)) as api:
        status = getattr(api.dns, method)(**arguments)

    assert status.blocking == "disabled"
    [request] = sent
    assert (request.method, request.url.path) == ("POST", "/api/dns/blocking")
    assert json.loads(request.content) == sent_body


@pytest.mark.anyio
@pytest.mark.parametrize(("method", "arguments", "sent_body"), CHANGES)
async def test_async_changing_blocking_posts_only_what_was_given(
    method: str, arguments: dict[str, Any], sent_body: dict[str, Any], serve: Serve, sent: list[httpx2.Request]
) -> None:
    async with AsyncPiHole(BASE_URL, auth=PiHoleAuth(PASSWORD), transport=serve(BLOCKING_BODY)) as api:
        status = await getattr(api.dns, method)(**arguments)

    assert status.blocking == "disabled"
    [request] = sent
    assert (request.method, request.url.path) == ("POST", "/api/dns/blocking")
    assert json.loads(request.content) == sent_body


# Resetting without a scope would switch blocking for everyone.
@pytest.mark.parametrize(
    ("change", "parameter"),
    [
        (lambda dns: dns.set_blocking(False, client="192.168.1.50", group="Kids"), "group"),
        (lambda dns: dns.reset_blocking(client="192.168.1.50", group="Kids"), "group"),
        (lambda dns: dns.reset_blocking(), "client"),
    ],
    ids=["set both", "reset both", "reset neither"],
)
def test_a_wrong_scope_is_refused_before_any_request(
    change: Callable[[Any], object], parameter: str, serve: Serve, sent: list[httpx2.Request]
) -> None:
    with (
        PiHole(BASE_URL, auth=PiHoleAuth(PASSWORD), transport=serve(BLOCKING_BODY)) as api,
        pytest.raises(ArgumentError) as error,
    ):
        change(api.dns)

    assert error.value.parameter == parameter
    assert sent == []


def test_ai_tools_mark_each_blocking_change_destructive_and_idempotent() -> None:
    tools = {tool.name: tool for tool in list_tools(PiHole(BASE_URL, auth=PiHoleAuth(PASSWORD)))}

    for name in ("dns_set_blocking", "dns_reset_blocking", "dns_allow_domain", "dns_cancel_allowed_domain"):
        assert (tools[name].read_only, tools[name].destructive, tools[name].idempotent) == (False, True, True)
    assert tools["dns_blocking"].read_only
