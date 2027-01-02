import builtins
import sys
from collections.abc import Callable
from typing import Any

import httpx2
import pytest
from click.testing import CliRunner
from clientx.tools import list_tools
from fastmcp import Client, FastMCP
from fastmcp.exceptions import ToolError

import gravitywell._cli.mcp
from gravitywell import AsyncPiHole, PiHoleAuth
from gravitywell._cli import cli
from gravitywell.mcp import Access, create_server
from gravitywell.models import CombinedQueries, CombinedStats, GravityUpdate, ReplicationReport

BASE_URL = "http://pi.hole"
SECONDARY_URL = "http://secondary.lan"
PASSWORD = "app-password"
# conftest.py's `serve` fixture.
type Serve = Callable[[object], httpx2.MockTransport]
ENV = {"PIHOLE_URL": BASE_URL, "PIHOLE_PASSWORD": PASSWORD, "PIHOLE_VERIFY": None}
PRIMARY = '[primary]\nurl = "http://primary.lan"\nverify = true\n'
SECONDARY = '[secondary]\nurl = "https://secondary.lan"\nverify = false\n'
# conftest.py's `write_config` fixture.
type WriteConfig = Callable[..., None]
REPORT = ReplicationReport(
    tables=["etc/pihole/gravity.db->group"],
    changed=["dns.upstreams"],
    skipped=[],
    gravity=GravityUpdate(output="  [✓] Done.\n", succeeded=True),
)
COMBINED = CombinedStats(
    queries=CombinedQueries(total=400, blocked=50, percent_blocked=12.5, forwarded=340, cached=10, frequency=1.0),
    active_clients=6,
    history=[],
    blocking=True,
    piholes=[],
    failed=[],
)


def pi_hole(url: str = BASE_URL, transport: httpx2.MockTransport | None = None) -> AsyncPiHole:
    return AsyncPiHole(url, auth=PiHoleAuth(PASSWORD), transport=transport)


def tool_names(**options: Any) -> set[str]:
    return {
        tool.name
        for tool in list_tools(pi_hole())
        if all(getattr(tool, hint) == value for hint, value in options.items())
    }


async def served(server: FastMCP) -> dict[str, tuple[bool | None, bool | None]]:
    async with Client(server) as client:
        tools = await client.list_tools()
    return {
        tool.name: (tool.annotations.read_only_hint, tool.annotations.destructive_hint)
        for tool in tools
        if tool.annotations is not None
    }


@pytest.mark.anyio
async def test_the_server_registers_only_read_only_tools_by_default() -> None:
    tools = await served(create_server(pi_hole()))

    assert set(tools) == tool_names(read_only=True)
    assert set(tools.values()) == {(True, False)}


@pytest.mark.anyio
async def test_write_access_adds_the_tools_that_destroy_nothing_and_destructive_access_adds_the_rest() -> None:
    writes = await served(create_server(pi_hole(), access=Access.WRITE))
    every = await served(create_server(pi_hole(), access=Access.DESTRUCTIVE))

    assert set(writes) == tool_names(destructive=False)
    assert set(every) == tool_names()
    assert {"config_add_dns_record", "domains_add"} <= set(writes)
    assert {"domains_delete", "action_restart_dns"}.isdisjoint(writes)


@pytest.mark.anyio
async def test_an_access_level_s_value_works_as_the_level() -> None:
    assert await served(create_server(pi_hole(), access="write")) == await served(  # type: ignore[arg-type]
        create_server(pi_hole(), access=Access.WRITE)
    )


def test_an_unknown_access_level_is_refused_with_the_known_ones() -> None:
    with pytest.raises(ValueError, match=r"Unknown access level: admin\. The levels are read, write, destructive\."):
        create_server(pi_hole(), access="admin")  # type: ignore[arg-type]


@pytest.mark.anyio
async def test_areas_keep_only_their_tools() -> None:
    tools = await served(create_server(pi_hole(), areas=["dns", "padd"], access=Access.DESTRUCTIVE))

    assert set(tools) == {
        "dns_allow_domain",
        "dns_blocking",
        "dns_cancel_allowed_domain",
        "dns_reset_blocking",
        "dns_set_blocking",
        "padd_summary",
    }


def test_every_tool_is_tagged_with_its_area_alone() -> None:
    # `--areas` keeps a tool by its first tag: the resource it's mounted as.
    tools = list_tools(pi_hole())

    assert [(tool.name, tool.tags) for tool in tools if tool.tags != (tool.name.split("_")[0],)] == []


def test_an_unknown_area_is_refused_with_the_known_ones() -> None:
    with pytest.raises(
        ValueError, match=r"Unknown areas: nope\. The areas are action, clients, .*replicate, .*stats\."
    ):
        create_server(pi_hole(), areas=["stats", "nope"])


@pytest.mark.anyio
async def test_a_tool_call_reaches_the_pi_hole_and_returns_its_model(serve: Serve, sent: list[httpx2.Request]) -> None:
    body = {"blocking": "enabled", "timer": None, "overrides": [], "allowances": [], "took": 0.0001}
    async with Client(create_server(pi_hole(transport=serve(body)))) as client:
        result = await client.call_tool("dns_blocking", {})

    assert result.structured_content == body
    assert [request.url.path for request in sent] == ["/api/dns/blocking"]


@pytest.mark.anyio
async def test_the_server_logs_out_of_each_pi_hole_when_it_stops() -> None:
    requests: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        requests.append(f"{request.method} {request.url.host}{request.url.path}")
        if request.url.path == "/api/auth":
            return httpx2.Response(200, json={"session": {"sid": "session-id"}, "took": 0.0})
        return httpx2.Response(
            200, json={"blocking": "enabled", "timer": None, "overrides": [], "allowances": [], "took": 0.0}
        )

    api = pi_hole(transport=httpx2.MockTransport(handler))
    secondary = pi_hole(SECONDARY_URL, httpx2.MockTransport(handler))
    async with Client(create_server(api, secondary=secondary)) as client:
        await client.call_tool("dns_blocking", {})

    # The secondary never logged in, so it has no session to log out of.
    assert requests == ["POST pi.hole/api/auth", "GET pi.hole/api/dns/blocking", "DELETE pi.hole/api/auth"]
    assert api.is_closed
    assert secondary.is_closed


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("secondary", "access", "areas", "replicates"),
    [
        pytest.param(True, Access.DESTRUCTIVE, None, True, id="secondary and destructive access"),
        pytest.param(True, Access.DESTRUCTIVE, ["replicate"], True, id="its area chosen"),
        pytest.param(False, Access.DESTRUCTIVE, None, False, id="no secondary"),
        pytest.param(True, Access.WRITE, None, False, id="write access"),
        pytest.param(True, Access.DESTRUCTIVE, ["stats"], False, id="its area left out"),
    ],
)
async def test_the_replicate_tool_needs_a_secondary_and_destructive_access(
    secondary: bool, access: Access, areas: list[str] | None, replicates: bool
) -> None:
    server = create_server(
        pi_hole(),
        secondary=pi_hole(SECONDARY_URL) if secondary else None,
        areas=areas,
        access=access,
    )
    tools = await served(server)

    assert ("replicate_to_secondary" in tools) is replicates
    assert ("replicate_to_secondary" in (server.instructions or "")) is replicates
    if replicates:
        assert tools["replicate_to_secondary"] == (False, True)


@pytest.mark.anyio
async def test_the_replicate_tool_replicates_the_server_s_pi_hole_onto_the_secondary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[AsyncPiHole, AsyncPiHole, bool]] = []

    async def areplicate(primary: AsyncPiHole, secondary: AsyncPiHole, *, update_gravity: bool) -> ReplicationReport:
        calls.append((primary, secondary, update_gravity))
        return REPORT

    monkeypatch.setattr("gravitywell._pair.areplicate", areplicate)
    api, secondary = pi_hole(), pi_hole(SECONDARY_URL)
    async with Client(create_server(api, secondary=secondary, access=Access.DESTRUCTIVE)) as client:
        result = await client.call_tool("replicate_to_secondary", {"update_gravity": False})

    assert calls == [(api, secondary, False)]
    assert result.structured_content == REPORT.model_dump(mode="json")


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("error", "message"),
    [
        pytest.param(
            httpx2.HTTPStatusError(
                "Forbidden",
                request=httpx2.Request("POST", f"{SECONDARY_URL}/api/teleporter"),
                response=httpx2.Response(403),
            ),
            "The secondary Pi-hole refused it (403). With application passwords, both Pi-holes need "
            "`webserver.api.app_sudo` on.",
            id="refused",
        ),
        pytest.param(
            httpx2.HTTPStatusError(
                "Server error",
                request=httpx2.Request("GET", f"{BASE_URL}/api/teleporter"),
                response=httpx2.Response(500),
            ),
            "The primary Pi-hole answered with an error (500).",
            id="an error",
        ),
        pytest.param(
            httpx2.ConnectError("refused", request=httpx2.Request("GET", f"{SECONDARY_URL}/api/config/dns")),
            "Couldn't reach the secondary Pi-hole (ConnectError).",
            id="unreachable",
        ),
        pytest.param(
            TimeoutError("The secondary didn't restart within 60 seconds of the restore."),
            "The secondary didn't restart within 60 seconds of the restore.",
            id="no restart",
        ),
    ],
)
async def test_the_replicate_tool_says_what_went_wrong_without_a_url(
    error: Exception, message: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def areplicate(*_: object, **__: object) -> ReplicationReport:
        raise error

    monkeypatch.setattr("gravitywell._pair.areplicate", areplicate)
    async with Client(create_server(pi_hole(), secondary=pi_hole(SECONDARY_URL), access=Access.DESTRUCTIVE)) as client:
        with pytest.raises(ToolError) as raised:
            await client.call_tool("replicate_to_secondary", {})

    assert str(raised.value) == message


BLOCKING_PATH = "/api/dns/blocking"
PAUSED = {"blocking": "disabled", "timer": 300.0, "overrides": [], "allowances": [], "took": 0.0001}


def blocking_transport(answer: httpx2.Response | None, changes: list[tuple[str, bytes]]) -> httpx2.MockTransport:
    """Answer logins, and a blocking change with `answer`, or `PAUSED`."""

    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.url.path == "/api/auth":
            return httpx2.Response(200, json={"session": {"sid": "sid-1"}, "took": 0.003})
        if request.url.path == BLOCKING_PATH:
            changes.append((request.url.host, request.content))
        return answer if answer is not None else httpx2.Response(200, json=PAUSED)

    return httpx2.MockTransport(handler)


def blocking_pair(
    primary: httpx2.Response | None = None, secondary: httpx2.Response | None = None
) -> tuple[FastMCP, list[tuple[str, bytes]]]:
    changes: list[tuple[str, bytes]] = []
    server = create_server(
        pi_hole(transport=blocking_transport(primary, changes)),
        secondary=pi_hole(SECONDARY_URL, blocking_transport(secondary, changes)),
        access=Access.DESTRUCTIVE,
    )
    return server, changes


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("secondary", "access", "areas", "served_"),
    [
        pytest.param(True, Access.DESTRUCTIVE, None, True, id="secondary and destructive access"),
        pytest.param(True, Access.DESTRUCTIVE, ["dns"], True, id="its area chosen"),
        pytest.param(False, Access.DESTRUCTIVE, None, False, id="no secondary"),
        pytest.param(True, Access.WRITE, None, False, id="write access"),
    ],
)
async def test_the_blocking_tool_for_both_needs_a_secondary_and_destructive_access(
    secondary: bool, access: Access, areas: list[str] | None, served_: bool
) -> None:
    server = create_server(
        pi_hole(), secondary=pi_hole(SECONDARY_URL) if secondary else None, areas=areas, access=access
    )
    tools = await served(server)

    assert ("dns_set_blocking_on_both" in tools) is served_
    assert ("dns_set_blocking_on_both" in (server.instructions or "")) is served_
    if served_:
        assert tools["dns_set_blocking_on_both"] == (False, True)


@pytest.mark.anyio
async def test_the_blocking_tool_for_both_changes_each_pi_hole_the_same_way() -> None:
    server, changes = blocking_pair()
    async with Client(server) as client:
        result = await client.call_tool("dns_set_blocking_on_both", {"blocking": False, "timer": 300})

    assert sorted(changes) == [
        ("pi.hole", b'{"blocking":false,"timer":300.0}'),
        ("secondary.lan", b'{"blocking":false,"timer":300.0}'),
    ]
    assert result.structured_content == {
        "piholes": [
            {"pihole": "primary", **PAUSED},
            {"pihole": "secondary", **PAUSED},
        ],
        "failed": [],
    }


@pytest.mark.anyio
async def test_the_blocking_tool_for_both_still_changes_one_when_the_other_fails() -> None:
    server, changes = blocking_pair(secondary=httpx2.Response(500))
    async with Client(server) as client:
        result = await client.call_tool("dns_set_blocking_on_both", {"blocking": False})

    assert len(changes) == 2
    assert result.structured_content == {
        "piholes": [{"pihole": "primary", **PAUSED}],
        "failed": [{"pihole": "secondary", "error": "It answered with an error (500)."}],
    }


@pytest.mark.anyio
async def test_the_blocking_tool_for_both_says_why_when_neither_changes_without_a_url() -> None:
    server, _ = blocking_pair(primary=httpx2.Response(500), secondary=httpx2.Response(503))
    async with Client(server) as client:
        with pytest.raises(ToolError) as raised:
            await client.call_tool("dns_set_blocking_on_both", {"blocking": True})

    assert str(raised.value) == (
        "Neither Pi-hole changed: the primary answered with an error (500), and the secondary answered with an "
        "error (503)."
    )


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("secondary", "areas", "combines"),
    [
        pytest.param(True, None, True, id="secondary"),
        pytest.param(True, ["insights"], True, id="its area chosen"),
        pytest.param(False, None, False, id="no secondary"),
        pytest.param(True, ["stats"], False, id="its area left out"),
    ],
)
async def test_the_combined_stats_tool_needs_a_secondary_and_is_read_only(
    secondary: bool, areas: list[str] | None, combines: bool
) -> None:
    server = create_server(pi_hole(), secondary=pi_hole(SECONDARY_URL) if secondary else None, areas=areas)
    tools = await served(server)

    assert ("insights_combined_stats" in tools) is combines
    assert ("insights_combined_stats" in (server.instructions or "")) is combines
    if combines:
        assert tools["insights_combined_stats"] == (True, False)


@pytest.mark.anyio
async def test_the_combined_stats_tool_combines_the_server_s_pi_hole_and_the_secondary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[AsyncPiHole, ...]] = []

    async def acombine_stats(*apis: AsyncPiHole) -> CombinedStats:
        calls.append(apis)
        return COMBINED

    monkeypatch.setattr("gravitywell._pair.acombine_stats", acombine_stats)
    api, secondary = pi_hole(), pi_hole(SECONDARY_URL)
    async with Client(create_server(api, secondary=secondary)) as client:
        result = await client.call_tool("insights_combined_stats", {})

    assert calls == [(api, secondary)]
    assert result.structured_content == COMBINED.model_dump(mode="json")


@pytest.mark.anyio
async def test_the_combined_stats_tool_says_why_when_neither_answers_without_a_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def acombine_stats(*_: AsyncPiHole) -> CombinedStats:
        raise httpx2.ConnectError("refused", request=httpx2.Request("GET", f"{BASE_URL}/api/stats/summary"))

    monkeypatch.setattr("gravitywell._pair.acombine_stats", acombine_stats)
    async with Client(create_server(pi_hole(), secondary=pi_hole(SECONDARY_URL))) as client:
        with pytest.raises(ToolError) as raised:
            await client.call_tool("insights_combined_stats", {})

    assert str(raised.value) == "Neither Pi-hole answered: the primary couldn't be reached (ConnectError)."


# `gravitywell mcp`


@pytest.fixture
def runs(monkeypatch: pytest.MonkeyPatch) -> list[tuple[FastMCP, dict[str, Any]]]:
    """Record `FastMCP.run` calls, so the command doesn't serve."""
    calls: list[tuple[FastMCP, dict[str, Any]]] = []

    def run(self: FastMCP, **kwargs: Any) -> None:
        calls.append((self, kwargs))

    monkeypatch.setattr(FastMCP, "run", run)
    return calls


@pytest.fixture
def created(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, object]]:
    """Record the URL, password and certificate check of each client made."""
    clients: list[dict[str, object]] = []

    # A client's `PiHoleAuth` is made first, as an argument to `AsyncPiHole`.
    def pi_hole_auth(password: str) -> PiHoleAuth:
        clients.append({"password": password})
        return PiHoleAuth(password)

    def async_pi_hole(url: str, **kwargs: Any) -> AsyncPiHole:
        clients[-1].update(url=url, verify=kwargs["verify"])
        return AsyncPiHole(url, **kwargs)

    monkeypatch.setattr("gravitywell._cli.pi_holes.AsyncPiHole", async_pi_hole)
    monkeypatch.setattr("gravitywell._cli.pi_holes.PiHoleAuth", pi_hole_auth)
    return clients


def mcp(*args: str, env: dict[str, str | None] | None = None) -> Any:
    """Run `gravitywell mcp ARGS`, or with `env`, `gravitywell --env mcp`."""
    root = [] if env is None else ["--env"]
    return CliRunner().invoke(cli, [*root, "mcp", *args], env=dict.fromkeys(ENV) | (env or {}))


def test_the_command_serves_the_saved_primary_by_default(
    write_config: WriteConfig, created: list[dict[str, object]], runs: list[tuple[FastMCP, dict[str, Any]]]
) -> None:
    write_config(PRIMARY, primary="primary-password")

    result = mcp()

    assert result.exit_code == 0, result.output
    assert created == [{"url": "http://primary.lan", "password": "primary-password", "verify": True}]
    [(server, kwargs)] = runs
    assert kwargs == {"transport": "stdio", "show_banner": False}
    assert server.name == "gravitywell"


def test_the_command_replicates_onto_a_saved_secondary_with_destructive_access(
    write_config: WriteConfig, runs: list[tuple[FastMCP, dict[str, Any]]]
) -> None:
    write_config(PRIMARY + SECONDARY, primary="primary-password", secondary="secondary-password")

    result = mcp("--access", "destructive", "--areas", "replicate")

    assert result.exit_code == 0, result.output
    [(server, _)] = runs
    assert "replicate_to_secondary" in (server.instructions or "")


def test_pihole_serves_the_saved_secondary_alone(
    write_config: WriteConfig, created: list[dict[str, object]], runs: list[tuple[FastMCP, dict[str, Any]]]
) -> None:
    write_config(PRIMARY + SECONDARY, primary="primary-password", secondary="secondary-password")

    result = mcp("--pihole", "secondary", "--access", "destructive")

    assert result.exit_code == 0, result.output
    assert created == [{"url": "https://secondary.lan", "password": "secondary-password", "verify": False}]
    [(server, _)] = runs
    assert "replicate_to_secondary" not in (server.instructions or "")


def test_env_serves_the_pi_hole_the_environment_names(
    created: list[dict[str, object]], runs: list[tuple[FastMCP, dict[str, Any]]]
) -> None:
    result = mcp(env=ENV | {"PIHOLE_VERIFY": "false"})

    assert result.exit_code == 0, result.output
    assert created == [{"url": BASE_URL, "password": PASSWORD, "verify": False}]


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--areas", "stats,nope"], "Invalid value for --areas: Unknown areas: nope."),
        (["--http", "::1"], "Put an IPv6 address in brackets, such as [::1] or [::1]:8000."),
        (["--http", "pi.lan:"], "Give [HOST][:PORT]"),
        (["--http", "pi.lan:http"], "Give [HOST][:PORT]"),
        (["--http", "70000"], "Give [HOST][:PORT]"),
        (["--http", "[::1"], "Give [HOST][:PORT]"),
        (["--http", "[pi.lan]:9000"], "Give [HOST][:PORT]"),
        (["--http", "[::1]9000"], "Give [HOST][:PORT]"),
        (["--http", "[::1]:"], "Give [HOST][:PORT]"),
    ],
)
def test_the_command_reports_a_wrong_option(
    args: list[str], message: str, runs: list[tuple[FastMCP, dict[str, Any]]]
) -> None:
    result = mcp(*args, env=ENV)

    assert (result.exit_code, message in result.output, runs) == (2, True, [])


@pytest.mark.parametrize(
    ("args", "host", "port", "warned"),
    [
        pytest.param(["--http"], "127.0.0.1", 8000, False, id="the default"),
        pytest.param(["--http", "9000"], "127.0.0.1", 9000, False, id="a port alone"),
        pytest.param(["--http", ":9000"], "127.0.0.1", 9000, False, id="a port after a colon"),
        pytest.param(["--http", "127.0.0.1"], "127.0.0.1", 8000, False, id="a host alone"),
        pytest.param(["--http", "localhost:9000"], "localhost", 9000, False, id="localhost"),
        pytest.param(["--http", "[::1]"], "::1", 8000, False, id="an IPv6 host alone"),
        pytest.param(["--http", "[::1]:9000"], "::1", 9000, False, id="an IPv6 host and port"),
        pytest.param(["--http", "0.0.0.0:9000"], "0.0.0.0", 9000, True, id="every address"),  # noqa: S104
    ],
)
def test_http_serves_at_an_address_and_warns_when_others_can_reach_it(
    args: list[str], host: str, port: int, warned: bool, runs: list[tuple[FastMCP, dict[str, Any]]]
) -> None:
    result = mcp(*args, env=ENV)

    assert result.exit_code == 0, result.output
    [(_, kwargs)] = runs
    assert kwargs == {"transport": "http", "host": host, "port": port, "show_banner": False}
    assert ("has no authentication" in result.output) is warned


def test_the_command_offers_the_server_s_access_levels() -> None:
    assert list(gravitywell._cli.mcp.ACCESS_LEVELS) == [level.value for level in Access]


@pytest.mark.parametrize(
    ("missing", "extra"),
    [pytest.param("fastmcp", True, id="the mcp extra"), pytest.param("gravitywell.mcp", False, id="gravitywell's own")],
)
def test_the_command_asks_for_the_mcp_extra_without_it(
    missing: str, extra: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_import = builtins.__import__

    def without(name: str, *args: Any, **kwargs: Any) -> Any:
        if name == missing or name.startswith(f"{missing}."):
            raise ModuleNotFoundError(f"No module named {name!r}", name=name)
        return real_import(name, *args, **kwargs)

    monkeypatch.delitem(sys.modules, "gravitywell.mcp")
    monkeypatch.setattr(builtins, "__import__", without)

    result = mcp(env=ENV)

    # A module of gravitywell's own missing is a bug, not a missing extra.
    if extra:
        assert (result.exit_code, 'pip install "gravitywell[mcp]"' in result.output) == (1, True)
    else:
        assert isinstance(result.exception, ModuleNotFoundError)
