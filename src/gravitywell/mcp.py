"""An MCP server for gravitywell's AI tools, built on FastMCP.

`gravitywell mcp` runs it for the saved Pi-holes, and `create_server` builds
the same server from a client of your own:

    import os

    from gravitywell import AsyncPiHole, PiHoleAuth
    from gravitywell.mcp import Access, create_server

    auth = PiHoleAuth(os.environ["PIHOLE_PASSWORD"])
    api = AsyncPiHole("http://pi.hole", auth=auth)
    create_server(api, areas=["insights", "stats"], access=Access.WRITE).run()

It registers the read-only tools by default. `Access.WRITE` adds the tools that
change something without deleting or overwriting anything, such as adding a
rule, and `Access.DESTRUCTIVE` adds the rest. Given a secondary, it adds
`insights_combined_stats`, and with `Access.DESTRUCTIVE`,
`replicate_to_secondary`. Given saved tokens, `load_tokens()`'s, it serves
over HTTP only to clients that send one, each the tools its token allows. It
needs the `mcp` extra: `pip install "gravitywell[mcp]"`.
"""

from collections.abc import AsyncGenerator, Callable, Collection, Sequence
from contextlib import AsyncExitStack, asynccontextmanager
from enum import StrEnum
from typing import Annotated

from clientx.fastmcp import fastmcp_tool
from clientx.tools import Tool, list_tools
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.auth import AccessToken, TokenVerifier
from fastmcp.server.dependencies import get_access_token
from fastmcp.server.middleware import AuthMiddleware, CallNext, Middleware, MiddlewareContext
from fastmcp.tools import Tool as FastMCPTool
from fastmcp.tools import ToolResult
from fastmcp.utilities.authorization import AuthContext
from fastmcp.utilities.logging import get_logger
from httpx2 import HTTPStatusError, RequestError
from mcp_types import CallToolRequestParams, ToolAnnotations
from pydantic import Field

from gravitywell import AsyncPiHole, __version__, acombine_stats, areplicate
from gravitywell._areas import REPLICATE, areas_of
from gravitywell._combine import reason
from gravitywell._tokens import TokenConfig, hash_token
from gravitywell.models import CombinedStats, ReplicationReport

__all__ = ["Access", "create_server"]


class Access(StrEnum):
    """What the tools may do, from the least allowed to the most.

    Each level includes the ones before it. As a `StrEnum`, each is its value,
    as `gravitywell mcp --access` takes it: `Access("write")` is `Access.WRITE`.

    Attributes:
        READ: The read-only tools, which change nothing.
        WRITE: Also those that change something without deleting or
            overwriting anything, such as adding a domain rule.
        DESTRUCTIVE: Every tool, including those that delete, flush,
            overwrite or restart, and `replicate_to_secondary`.
    """

    READ = "read"
    WRITE = "write"
    DESTRUCTIVE = "destructive"


# The area of the tool that combines the two Pi-holes' statistics.
_INSIGHTS = "insights"

_INSTRUCTIONS = """\
These tools inspect and manage a Pi-hole, the network-wide DNS sinkhole that \
blocks ads and trackers for every device that uses it as its DNS server. They \
call the Pi-hole's REST API through gravitywell, a third-party client.

- To check whether the Pi-hole is all right, start with \
`insights_check_health`, and for its activity, `padd_summary`.
- To see why a domain is blocked or allowed, use `insights_explain_domain`, \
and to identify a device by its IP address, `insights_explain_client`. Each \
gathers several endpoints in one call.
- Times are in UTC. Statistics cover the last 24 hours unless a tool takes a \
time range.
- Which tools exist depends on how the server was started: read-only ones by \
default, and tools that change the Pi-hole only if the user allowed them.
"""

_COMBINED_INSTRUCTIONS = """\
- This Pi-hole is the primary of two, and devices may use either. For the \
network's activity, such as how much was blocked or how many devices are \
active, use `insights_combined_stats`: the other tools see this Pi-hole only.
"""

REPLICATE_INSTRUCTIONS = """\
- Make changes on this Pi-hole, the primary, then call \
`replicate_to_secondary` when the user asks to sync the Pi-holes, so devices \
that use the secondary get the same answers.
"""

_COMBINED_DESCRIPTION = """\
Combine this Pi-hole's and the secondary's activity in the last 24 hours, as the network's.

Use it for questions about the whole network, such as how many queries were \
blocked or how many devices are active: devices may use either Pi-hole, and the \
other statistics tools see this one only. It adds up the queries and their \
10-minute history, works out the share blocked from the sums, and counts each \
device once by IP address, though it used both. `piholes` holds each Pi-hole's \
own summary, blocking status, messages, updates and FTL uptime in milliseconds, this Pi-hole first; \
a Pi-hole that didn't answer is in `failed` instead, and the totals leave it \
out. It changes nothing.\
"""

REPLICATE_DESCRIPTION = """\
Copy this Pi-hole's rules, lists and DNS settings to the secondary Pi-hole, once.

Use it when the user asks to sync the Pi-holes, such as after changing this \
Pi-hole's domain rules, lists, groups, clients or DNS settings. It copies them \
as they are now: the secondary doesn't follow later changes, so call it again \
after them. It replaces the secondary's groups, lists, domain rules and clients with this \
Pi-hole's, and sets its `dns`, `resolver` and `database` settings, such as \
local DNS records and upstreams, to this Pi-hole's. The secondary keeps its own \
passwords, web server, DHCP and NTP settings, the interface, port, listening \
mode and reply addresses of its DNS server, and settings an environment \
variable sets there, which the result lists as skipped. It never changes this \
Pi-hole. The secondary's DNS pauses for a few seconds while FTL restarts, and \
the gravity update takes up to a few minutes. With application passwords, both \
Pi-holes need `webserver.api.app_sudo` on, or it fails with an error (403).\
"""


# Shown in FastMCP's log, with its own lines.
_logger = get_logger(__name__)


def _allowed(read_only: bool, destructive: bool, access: Access) -> bool:
    if read_only:
        return True
    if destructive:
        return access is Access.DESTRUCTIVE
    return access in (Access.WRITE, Access.DESTRUCTIVE)


def _chosen(area: str, areas: Collection[str] | None) -> bool:
    """Whether `areas` includes `area`: every area does, without a choice."""
    return areas is None or area in areas


def _serves(tool: Tool, areas: Collection[str] | None, access: Access) -> bool:
    """Whether the server serves a tool: in an area chosen, and allowed."""
    return _chosen(tool.tags[0], areas) and _allowed(tool.read_only, tool.destructive, access)


def _serves_replicate(areas: Collection[str] | None, access: Access) -> bool:
    """Whether the server serves `replicate_to_secondary`, given a secondary.

    It's destructive, as it overwrites the secondary, and in its own area.
    """
    return access is Access.DESTRUCTIVE and _chosen(REPLICATE, areas)


class _TokenVerifier(TokenVerifier):
    """Accept the saved tokens, by their hashes, as the clients they name."""

    def __init__(self, tokens: Sequence[TokenConfig]) -> None:
        super().__init__()
        self._tokens = {token.sha256: token for token in tokens}

    async def verify_token(self, token: str) -> AccessToken | None:
        # A dictionary lookup's timing tells nothing useful: it's by a hash of
        # 256 random bits, not by the token.
        saved = self._tokens.get(hash_token(token))
        if saved is None:
            return None
        return AccessToken(token=token, client_id=saved.name, scopes=[])


def _token_check(tokens: Sequence[TokenConfig]) -> Callable[[AuthContext], bool]:
    """Build the check that allows a token the tools of its level and areas.

    It reads a tool's area from its tag, and its level from its hints, as
    `create_server` chooses the tools it serves.
    """
    by_name = {token.name: token for token in tokens}

    def check(context: AuthContext) -> bool:
        saved = None if context.token is None else by_name.get(context.token.client_id)
        tool = context.component
        if saved is None or not isinstance(tool, FastMCPTool) or tool.annotations is None:
            return False
        hints = tool.annotations
        area = next(iter(tool.tags))
        return _chosen(area, saved.areas) and _allowed(
            hints.read_only_hint is True, hints.destructive_hint is not False, Access(saved.access)
        )

    return check


class _LogCalls(Middleware):
    """Log each tool call a token is allowed, by the token's name."""

    async def on_call_tool(
        self, context: MiddlewareContext[CallToolRequestParams], call_next: CallNext[CallToolRequestParams, ToolResult]
    ) -> ToolResult:
        token = get_access_token()
        _logger.info("%s called %s", "?" if token is None else token.client_id, context.message.name)
        return await call_next(context)


def _check_tokens(tokens: Sequence[TokenConfig], known: Collection[str]) -> None:
    """Raise `ValueError` for a shared name or hash, or an unknown area."""
    for attribute in ("name", "sha256"):
        values = [getattr(token, attribute) for token in tokens]
        if len(set(values)) < len(values):
            raise ValueError(f"Two tokens have the same {attribute}.")
    for token in tokens:
        unknown = sorted(set(token.areas or ()) - set(known))
        if unknown:
            raise ValueError(
                f"Unknown areas for the token {token.name}: {', '.join(unknown)}. The areas are {', '.join(known)}."
            )


def _combined_tool(api: AsyncPiHole, secondary: AsyncPiHole) -> FastMCPTool:
    """Build the tool that combines `api`'s and `secondary`'s statistics.

    A ClientX tool belongs to one client, so this one is FastMCP's own.
    """

    async def insights_combined_stats() -> CombinedStats:
        try:
            return await acombine_stats(api, secondary)
        except (HTTPStatusError, RequestError) as error:
            # Raised only when neither answered: the primary's error.
            raise ToolError(f"Neither Pi-hole answered: the primary {reason(error)}.") from error

    return FastMCPTool.from_function(
        insights_combined_stats,
        description=_COMBINED_DESCRIPTION,
        tags={_INSIGHTS},
        annotations=ToolAnnotations(
            read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False
        ),
    )


def _replicate_tool(api: AsyncPiHole, secondary: AsyncPiHole) -> FastMCPTool:
    """Build the tool that replicates `api` onto `secondary`.

    A ClientX tool belongs to one client, so this one is FastMCP's own. Its
    errors are written for the model, as ClientX's are, and never hold a URL.
    """

    def which(error: HTTPStatusError | RequestError) -> str:
        return "secondary" if error.request.url.host == secondary.base_url.host else "primary"

    async def replicate_to_secondary(
        update_gravity: Annotated[
            bool,
            Field(
                description="Whether to update the secondary's gravity afterwards, so lists it didn't have take "
                "effect. Without it, they block nothing there until its next update."
            ),
        ] = True,
    ) -> ReplicationReport:
        try:
            return await areplicate(api, secondary, update_gravity=update_gravity)
        except HTTPStatusError as error:
            status = error.response.status_code
            if status == 403:
                raise ToolError(
                    f"The {which(error)} Pi-hole refused it (403). With application passwords, both Pi-holes need "
                    "`webserver.api.app_sudo` on."
                ) from error
            raise ToolError(f"The {which(error)} Pi-hole answered with an error ({status}).") from error
        except RequestError as error:
            raise ToolError(f"Couldn't reach the {which(error)} Pi-hole ({type(error).__name__}).") from error
        except TimeoutError as error:
            raise ToolError(str(error)) from error

    return FastMCPTool.from_function(
        replicate_to_secondary,
        description=REPLICATE_DESCRIPTION,
        tags={REPLICATE},
        annotations=ToolAnnotations(
            read_only_hint=False, destructive_hint=True, idempotent_hint=True, open_world_hint=False
        ),
    )


def create_server(
    api: AsyncPiHole,
    *,
    secondary: AsyncPiHole | None = None,
    areas: Collection[str] | None = None,
    access: Access = Access.READ,
    tokens: Collection[TokenConfig] | None = None,
) -> FastMCP:
    """Build an MCP server with `api`'s AI tools.

    It registers the tools of the areas named, or of every area, that `access`
    allows. With a `secondary`, it also registers `insights_combined_stats`, in
    the `insights` area, which combines both Pi-holes' statistics, and with
    `Access.DESTRUCTIVE`, `replicate_to_secondary`, in the `replicate` area,
    which copies `api`'s rules, lists and DNS settings to the secondary when
    called. The server closes the clients, logging out, when it stops.

    With `tokens`, over HTTP, it refuses a request without a saved token
    (401), and offers each token only the tools its access level and areas
    allow, of those `access` and `areas` allow: they're the most any token
    gets. It logs each tool call with the token's name. An empty `tokens`
    refuses every request. Over stdio, which has no requests to check, every
    tool is offered, as without tokens.

    Args:
        api: The client the tools call the Pi-hole through: the primary, when
            there's a secondary.
        secondary: A client for a secondary Pi-hole, to combine statistics
            with and replicate `api` onto.
        areas: API areas, such as `stats` and `queries`: the first part of a
            tool's name, and its tag. Every area by default.
        access: What the tools may do: the read-only tools by default. Its
            value, such as `"write"`, works too.
        tokens: The tokens the server accepts over HTTP, such as
            `gravitywell.config.load_tokens()`'s. `None` serves without them.

    Raises:
        ValueError: If an area isn't one of gravitywell's, `access` isn't an
            access level, or two tokens share a name or a hash, or a token has
            an unknown area.
    """
    try:
        access = Access(access)
    except ValueError:
        levels = ", ".join(level.value for level in Access)
        raise ValueError(f"Unknown access level: {access}. The levels are {levels}.") from None
    tools = list_tools(api)
    known = areas_of(tools)
    unknown = sorted(set(areas or ()) - set(known))
    if unknown:
        raise ValueError(f"Unknown areas: {', '.join(unknown)}. The areas are {', '.join(known)}.")
    saved = None if tokens is None else list(tokens)
    if saved is not None:
        _check_tokens(saved, known)
    kept = [tool for tool in tools if _serves(tool, areas, access)]
    served = [fastmcp_tool(tool) for tool in kept]
    instructions = _INSTRUCTIONS
    if secondary is not None and _chosen(_INSIGHTS, areas):
        # With the other insights tools, which lead the list.
        insights = sum(tool.tags[0] == _INSIGHTS for tool in kept)
        served.insert(insights, _combined_tool(api, secondary))
        instructions += _COMBINED_INSTRUCTIONS
    if secondary is not None and _serves_replicate(areas, access):
        served.append(_replicate_tool(api, secondary))
        instructions += REPLICATE_INSTRUCTIONS
    clients = [api] if secondary is None else [api, secondary]

    @asynccontextmanager
    async def close_clients(server: FastMCP) -> AsyncGenerator[None]:
        # Each closes, logging out, even if another fails to.
        async with AsyncExitStack() as stack:
            for client in clients:
                stack.push_async_callback(client.aclose)
            yield

    return FastMCP(
        "gravitywell",
        instructions=instructions,
        version=__version__,
        tools=served,
        lifespan=close_clients,
        auth=None if saved is None else _TokenVerifier(saved),
        # The check is first, so outermost: only the calls it allows are logged.
        middleware=None if saved is None else [AuthMiddleware(auth=_token_check(saved)), _LogCalls()],
    )
