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

from clientx.fastmcp import fastmcp_tool
from clientx.tools import Tool, list_tools
from fastmcp import FastMCP
from fastmcp.server.auth import AccessToken, TokenVerifier
from fastmcp.server.dependencies import get_access_token
from fastmcp.server.middleware import AuthMiddleware, CallNext, Middleware, MiddlewareContext
from fastmcp.tools import Tool as FastMCPTool
from fastmcp.tools import ToolResult
from fastmcp.utilities.authorization import AuthContext
from fastmcp.utilities.logging import get_logger
from mcp_types import CallToolRequestParams

from gravitywell import AsyncPiHole, __version__
from gravitywell._areas import all_tools, areas_of
from gravitywell._pair import PiHolePair
from gravitywell._tokens import TokenConfig, hash_token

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


def _with_pair_tools(tools: list[Tool], pair_tools: list[Tool]) -> list[Tool]:
    """Put each of the tool set's tools after the last of its area's.

    So `insights_combined_stats` follows the other insights tools, which lead
    the list, and `replicate_to_secondary`, in an area of its own, comes last.
    """
    merged = list(tools)
    for tool in pair_tools:
        area = tool.tags[0]
        last = max((i for i, each in enumerate(merged) if each.tags[0] == area), default=len(merged) - 1)
        merged.insert(last + 1, tool)
    return merged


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
    known = areas_of(all_tools(api))
    unknown = sorted(set(areas or ()) - set(known))
    if unknown:
        raise ValueError(f"Unknown areas: {', '.join(unknown)}. The areas are {', '.join(known)}.")
    saved = None if tokens is None else list(tokens)
    if saved is not None:
        _check_tokens(saved, known)
    if secondary is not None:
        tools = _with_pair_tools(tools, list_tools(PiHolePair(api, secondary)))
    kept = [tool for tool in tools if _serves(tool, areas, access)]
    names = {tool.name for tool in kept}
    instructions = _INSTRUCTIONS
    if "insights_combined_stats" in names:
        instructions += _COMBINED_INSTRUCTIONS
    if "replicate_to_secondary" in names:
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
        tools=[fastmcp_tool(tool) for tool in kept],
        lifespan=close_clients,
        auth=None if saved is None else _TokenVerifier(saved),
        # The check is first, so outermost: only the calls it allows are logged.
        middleware=None if saved is None else [AuthMiddleware(auth=_token_check(saved)), _LogCalls()],
    )
