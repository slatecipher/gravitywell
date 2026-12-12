import builtins
import logging
import sys
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx2
import pytest
from click.testing import CliRunner
from clientx.tools import list_tools
from fastmcp import Client, FastMCP
from fastmcp.client.transports import StreamableHttpTransport
from fastmcp.exceptions import ToolError

import gravitywell._cli.mcp
from gravitywell import AsyncPiHole, PiHoleAuth
from gravitywell._cli import cli
from gravitywell._tokens import hash_token, save_tokens
from gravitywell.config import TokenConfig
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

    assert set(tools) == {"dns_blocking", "dns_set_blocking", "padd_summary"}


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
    body = {"blocking": "enabled", "timer": None, "took": 0.0001}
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
        return httpx2.Response(200, json={"blocking": "enabled", "timer": None, "took": 0.0})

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


# Tokens

ADMIN = TokenConfig("admin", hash_token("admin-token"), "destructive")
GUEST = TokenConfig("guest", hash_token("guest-token"), "read", ("dns", "padd"))


@asynccontextmanager
async def over_http(server: FastMCP, token: str | None) -> AsyncGenerator[Client[Any]]:
    """Connect to `server` over HTTP, in memory, sending `token` if given."""
    app = server.http_app()

    # FastMCP passes more than MCP's factory protocol names, such as
    # `follow_redirects`, and recommends `**kwargs`, which the protocol refuses.
    def factory(**kwargs: Any) -> httpx2.AsyncClient:
        return httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), **kwargs)

    transport = StreamableHttpTransport(
        "http://gravitywell/mcp",
        auth=token,
        httpx_client_factory=factory,  # pyright: ignore[reportArgumentType]
    )
    async with app.router.lifespan_context(app), Client(transport) as client:
        yield client


async def status_of(server: FastMCP, token: str | None) -> int:
    """Return the status the server answers an HTTP request with."""
    app = server.http_app()
    headers = {} if token is None else {"Authorization": f"Bearer {token}"}
    async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app)) as http:
        return (await http.post("http://gravitywell/mcp", json={}, headers=headers)).status_code


async def offered(server: FastMCP, token: str) -> set[str]:
    async with over_http(server, token) as client:
        return {tool.name for tool in await client.list_tools()}


@pytest.mark.anyio
async def test_a_token_is_offered_only_the_tools_its_level_and_areas_allow() -> None:
    server = create_server(pi_hole(), access=Access.DESTRUCTIVE, tokens=[ADMIN, GUEST])

    assert await offered(server, "admin-token") == tool_names()
    assert await offered(server, "guest-token") == {"dns_blocking", "padd_summary"}


@pytest.mark.anyio
async def test_the_server_s_own_tools_are_offered_by_their_level_and_area() -> None:
    reader = TokenConfig("reader", hash_token("reader-token"), "read", ("insights", "replicate"))
    server = create_server(pi_hole(), secondary=pi_hole(SECONDARY_URL), access=Access.DESTRUCTIVE, tokens=[reader])

    tools = await offered(server, "reader-token")

    assert "insights_combined_stats" in tools
    assert "replicate_to_secondary" not in tools


@pytest.mark.anyio
@pytest.mark.parametrize("token", [None, "wrong-token"], ids=["none", "wrong"])
async def test_a_request_without_a_saved_token_is_refused(token: str | None) -> None:
    assert await status_of(create_server(pi_hole(), tokens=[ADMIN]), token) == 401


@pytest.mark.anyio
async def test_no_tokens_refuses_every_request() -> None:
    assert await status_of(create_server(pi_hole(), tokens=[]), "admin-token") == 401


@pytest.mark.anyio
async def test_a_token_cannot_call_a_tool_it_is_not_offered(serve: Serve, sent: list[httpx2.Request]) -> None:
    server = create_server(pi_hole(transport=serve({})), access=Access.DESTRUCTIVE, tokens=[GUEST])

    async with over_http(server, "guest-token") as client:
        with pytest.raises(ToolError, match="dns_set_blocking"):
            await client.call_tool("dns_set_blocking", {"blocking": False})

    assert sent == []


@pytest.mark.anyio
async def test_access_and_areas_cap_every_token() -> None:
    server = create_server(pi_hole(), areas=["dns", "domains"], access=Access.WRITE, tokens=[ADMIN])

    assert await offered(server, "admin-token") == {
        name for name in tool_names(destructive=False) if name.split("_")[0] in ("dns", "domains")
    }


@pytest.mark.anyio
async def test_each_tool_call_a_token_makes_is_logged_with_its_name(serve: Serve) -> None:
    body = {"blocking": "enabled", "timer": None, "took": 0.0001}
    server = create_server(pi_hole(transport=serve(body)), tokens=[GUEST])
    # FastMCP's loggers don't propagate to the root, where caplog listens.
    logger = logging.getLogger("fastmcp.gravitywell.mcp")
    records: list[logging.LogRecord] = []
    handler = logging.Handler(logging.INFO)
    handler.emit = records.append  # type: ignore[method-assign]
    logger.addHandler(handler)
    try:
        async with over_http(server, "guest-token") as client:
            await client.call_tool("dns_blocking", {})
    finally:
        logger.removeHandler(handler)

    assert [record.getMessage() for record in records] == ["guest called dns_blocking"]


@pytest.mark.parametrize(
    ("tokens", "message"),
    [
        pytest.param([ADMIN, TokenConfig("admin", "0" * 64, "read")], "Two tokens have the same name.", id="name"),
        pytest.param(
            [ADMIN, TokenConfig("other", ADMIN.sha256, "read")], "Two tokens have the same sha256.", id="hash"
        ),
        pytest.param(
            [TokenConfig("guest", "0" * 64, "read", ("nope",))], "Unknown areas for the token guest: nope.", id="area"
        ),
    ],
)
def test_wrong_tokens_are_refused(tokens: list[TokenConfig], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        create_server(pi_hole(), tokens=tokens)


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

    monkeypatch.setattr("gravitywell._cli.shared.AsyncPiHole", async_pi_hole)
    monkeypatch.setattr("gravitywell._cli.shared.PiHoleAuth", pi_hole_auth)
    return clients


def mcp(*args: str, env: dict[str, str | None] | None = None) -> Any:
    return CliRunner().invoke(cli, ["mcp", *args], env=env if env is not None else dict.fromkeys(ENV))


def test_the_command_serves_the_saved_primary_by_default(
    write_config: WriteConfig, created: list[dict[str, object]], runs: list[tuple[FastMCP, dict[str, Any]]]
) -> None:
    write_config(PRIMARY, primary="primary-password")

    result = mcp(env=ENV)

    assert result.exit_code == 0, result.output
    # The environment doesn't count without --env.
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


def test_pihole_secondary_needs_a_saved_secondary(
    write_config: WriteConfig, created: list[dict[str, object]], runs: list[tuple[FastMCP, dict[str, Any]]]
) -> None:
    write_config(PRIMARY, primary="primary-password")

    result = mcp("--pihole", "secondary")

    assert (result.exit_code, "No secondary is saved" in result.output, created, runs) == (2, True, [], [])


@pytest.mark.parametrize(
    ("config", "message"),
    [
        pytest.param(None, "No Pi-hole is saved: save one with `gravitywell setup`, or serve", id="nothing saved"),
        pytest.param(PRIMARY + '[secondary]\nurl = "pi-2"\nverify = true\n', "url in [secondary]", id="broken"),
    ],
)
def test_the_command_reports_saved_pi_holes_it_cannot_load(
    config: str | None, message: str, write_config: WriteConfig, runs: list[tuple[FastMCP, dict[str, Any]]]
) -> None:
    if config is not None:
        write_config(config, primary="primary-password")

    result = mcp()

    assert (result.exit_code != 0, message in result.output, runs) == (True, True, [])


def test_env_serves_the_pi_hole_the_environment_names(
    created: list[dict[str, object]], runs: list[tuple[FastMCP, dict[str, Any]]]
) -> None:
    result = mcp("--env", env=ENV | {"PIHOLE_VERIFY": "false"})

    assert result.exit_code == 0, result.output
    assert created == [{"url": BASE_URL, "password": PASSWORD, "verify": False}]


def test_an_env_file_supplies_the_settings_as_written(
    tmp_path: Path, created: list[dict[str, object]], runs: list[tuple[FastMCP, dict[str, Any]]]
) -> None:
    env_file = tmp_path / "pihole.env"
    env_file.write_text("# The test Pi-hole\nPIHOLE_URL=http://pi.hole\nPIHOLE_PASSWORD=pa${HOME}ss\n")

    result = mcp("--env-file", str(env_file))

    assert result.exit_code == 0, result.output
    assert created == [{"url": "http://pi.hole", "password": "pa${HOME}ss", "verify": True}]


def test_variables_already_set_win_over_the_env_file(
    tmp_path: Path, created: list[dict[str, object]], runs: list[tuple[FastMCP, dict[str, Any]]]
) -> None:
    env_file = tmp_path / "pihole.env"
    env_file.write_text("PIHOLE_URL=http://from-the-file\nPIHOLE_PASSWORD=from-the-file\n")

    result = mcp("--env-file", str(env_file), env=ENV)

    assert result.exit_code == 0, result.output
    assert created == [{"url": BASE_URL, "password": PASSWORD, "verify": True}]


@pytest.mark.parametrize(
    ("args", "env", "message"),
    [
        (["--env"], {"PIHOLE_URL": None}, "Set PIHOLE_URL to the Pi-hole's URL"),
        (["--env"], {"PIHOLE_URL": "pi.hole"}, "PIHOLE_URL must be an http:// or https:// URL"),
        (["--env"], {"PIHOLE_PASSWORD": None}, "Set PIHOLE_PASSWORD to the Pi-hole's application password."),
        (["--env"], {"PIHOLE_VERIFY": "/no/such/ca.pem"}, "PIHOLE_VERIFY: can't read /no/such/ca.pem"),
        (["--env"], {"PIHOLE_VERIFY": __file__}, "PIHOLE_VERIFY: Can't load the CA file"),
        (["--env", "--pihole", "primary"], {}, "--pihole serves a saved Pi-hole: leave out --env."),
        (["--env", "--areas", "stats,nope"], {}, "Invalid value for --areas: Unknown areas: nope."),
        (["--env", "--http", "::1"], {}, "Put an IPv6 address in brackets, such as [::1] or [::1]:8000."),
        (["--env", "--http", "pi.lan:"], {}, "Give [HOST][:PORT]"),
        (["--env", "--http", "pi.lan:http"], {}, "Give [HOST][:PORT]"),
        (["--env", "--http", "70000"], {}, "Give [HOST][:PORT]"),
        (["--env", "--http", "[::1"], {}, "Give [HOST][:PORT]"),
        (["--env", "--http", "[pi.lan]:9000"], {}, "Give [HOST][:PORT]"),
        (["--env", "--http", "[::1]9000"], {}, "Give [HOST][:PORT]"),
        (["--env", "--http", "[::1]:"], {}, "Give [HOST][:PORT]"),
    ],
)
def test_the_command_reports_what_is_missing_or_wrong(
    args: list[str], env: dict[str, str | None], message: str, runs: list[tuple[FastMCP, dict[str, Any]]]
) -> None:
    result = mcp(*args, env=ENV | env)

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
    result = mcp("--env", *args, env=ENV)

    assert result.exit_code == 0, result.output
    [(_, kwargs)] = runs
    assert kwargs == {"transport": "http", "host": host, "port": port, "show_banner": False}
    assert ("has no authentication" in result.output) is warned


@pytest.fixture
def servers(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Record the access and tokens of each server the command creates."""
    calls: list[dict[str, Any]] = []

    def create(api: AsyncPiHole, **kwargs: Any) -> FastMCP:
        calls.append({"access": kwargs["access"], "tokens": kwargs["tokens"]})
        return create_server(api, **kwargs)

    monkeypatch.setattr("gravitywell.mcp.create_server", create)
    return calls


@pytest.mark.usefixtures("config_dir", "runs")
def test_with_tokens_saved_http_requires_one_and_each_token_s_level_applies(servers: list[dict[str, Any]]) -> None:
    save_tokens([ADMIN, GUEST])

    result = mcp("--env", "--http", "0.0.0.0", env=ENV)  # noqa: S104

    assert result.exit_code == 0, result.output
    assert servers == [{"access": Access.DESTRUCTIVE, "tokens": [ADMIN, GUEST]}]
    assert "requiring one of the 2 tokens saved in" in result.output
    assert "has no authentication" not in result.output


@pytest.mark.usefixtures("config_dir", "runs")
def test_access_caps_the_saved_tokens(servers: list[dict[str, Any]]) -> None:
    save_tokens([ADMIN])

    result = mcp("--env", "--http", "--access", "write", env=ENV)

    assert result.exit_code == 0, result.output
    assert servers == [{"access": Access.WRITE, "tokens": [ADMIN]}]


@pytest.mark.usefixtures("config_dir", "runs")
def test_stdio_ignores_the_saved_tokens(servers: list[dict[str, Any]]) -> None:
    save_tokens([ADMIN])

    result = mcp("--env", env=ENV)

    assert result.exit_code == 0, result.output
    assert servers == [{"access": Access.READ, "tokens": None}]


@pytest.mark.usefixtures("config_dir", "runs")
def test_http_with_a_tokens_file_holding_none_warns_that_it_refuses_every_request(
    servers: list[dict[str, Any]],
) -> None:
    save_tokens([])

    result = mcp("--env", "--http", env=ENV)

    assert result.exit_code == 0, result.output
    assert servers == [{"access": Access.DESTRUCTIVE, "tokens": []}]
    assert "holds no token, so the server refuses every request" in result.output


@pytest.mark.parametrize(
    ("toml", "message"),
    [
        pytest.param('[guest]\nsha256 = "nope"\naccess = "read"\n', "sha256 in [guest]", id="wrong value"),
        pytest.param(
            f'[guest]\nsha256 = "{"0" * 64}"\naccess = "read"\nareas = ["nope"]\n',
            "The token for guest in",
            id="unknown area",
        ),
    ],
)
def test_the_command_reports_saved_tokens_it_cannot_use(
    config_dir: Path, toml: str, message: str, runs: list[tuple[FastMCP, dict[str, Any]]]
) -> None:
    (config_dir / "tokens.toml").write_text(toml, encoding="utf-8")

    result = mcp("--env", "--http", env=ENV)

    assert (result.exit_code, message in result.output, "tokens.toml" in result.output, runs) == (1, True, True, [])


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

    result = mcp("--env", env=ENV)

    # A module of gravitywell's own missing is a bug, not a missing extra.
    if extra:
        assert (result.exit_code, 'pip install "gravitywell[mcp]"' in result.output) == (1, True)
    else:
        assert isinstance(result.exception, ModuleNotFoundError)
