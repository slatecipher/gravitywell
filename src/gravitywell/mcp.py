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
rule, and `Access.DESTRUCTIVE` adds the rest. Given other Pi-holes too, it
adds `insights_combined_stats`, and with `Access.DESTRUCTIVE`,
`dns_set_blocking_on_all`. It needs the `mcp` extra:
`pip install "gravitywell[mcp]"`.
"""

from collections import Counter
from collections.abc import AsyncGenerator, Collection, Sequence
from contextlib import AsyncExitStack, asynccontextmanager
from enum import StrEnum

from clientx.fastmcp import fastmcp_tool
from clientx.tools import Tool, list_tools
from fastmcp import FastMCP

from gravitywell import AsyncPiHole, __version__
from gravitywell._several import SeveralPiHoles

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
            overwrite or restart, and with other Pi-holes,
            `dns_set_blocking_on_all`.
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
- This Pi-hole is called {name}, and the network has others: {others}. \
Devices may use any of them. For the network's activity, such as how much was \
blocked or how many devices are active, use `insights_combined_stats`: the \
other tools see this Pi-hole only.
"""

_BLOCKING_INSTRUCTIONS = """\
- To turn blocking on or off, or pause it, for the network, or for one \
device or group, use \
`dns_set_blocking_on_all`, which changes every Pi-hole: `dns_set_blocking` \
changes this one only. Pi-holes in a cluster don't share it either.
"""


def _allowed(tool: Tool, access: Access) -> bool:
    if tool.read_only:
        return True
    if tool.destructive:
        return access is Access.DESTRUCTIVE
    return access in (Access.WRITE, Access.DESTRUCTIVE)


def _chosen(area: str, areas: Collection[str] | None) -> bool:
    """Whether `areas` includes `area`: every area does, without a choice."""
    return areas is None or area in areas


def _serves(tool: Tool, areas: Collection[str] | None, access: Access) -> bool:
    """Whether the server serves a tool: in an area chosen, and allowed."""
    return _chosen(tool.tags[0], areas) and _allowed(tool, access)


def _with_shared_tools(tools: list[Tool], shared: list[Tool]) -> list[Tool]:
    """Put each of the tool set's tools after the last of its area's.

    So `insights_combined_stats` follows the other insights tools, which lead
    the list.
    """
    merged = list(tools)
    for tool in shared:
        area = tool.tags[0]
        last = max(i for i, each in enumerate(merged) if each.tags[0] == area)
        merged.insert(last + 1, tool)
    return merged


def create_server(
    api: AsyncPiHole,
    *,
    others: Sequence[AsyncPiHole] = (),
    areas: Collection[str] | None = None,
    access: Access = Access.READ,
) -> FastMCP:
    """Build an MCP server with `api`'s AI tools.

    It registers the tools of the areas named, or of every area, that `access`
    allows. With `others`, it also registers `insights_combined_stats`, in the
    `insights` area, which combines every Pi-hole's statistics, and with
    `Access.DESTRUCTIVE`, `dns_set_blocking_on_all`, in the `dns` area, which
    turns blocking on or off on every one. Those tools call each Pi-hole by its
    client's `name`. The server closes the clients, logging out, when it stops.

    Args:
        api: The client the tools call the Pi-hole through.
        others: Clients for the network's other Pi-holes, to combine
            statistics with, and change blocking on.
        areas: API areas, such as `stats` and `queries`: the first part of a
            tool's name, and its tag. Every area by default.
        access: What the tools may do: the read-only tools by default. Its
            value, such as `"write"`, works too.

    Raises:
        ValueError: If an area isn't one of gravitywell's, `access` isn't an
            access level, or two Pi-holes have the same name.
    """
    try:
        access = Access(access)
    except ValueError:
        levels = ", ".join(level.value for level in Access)
        raise ValueError(f"Unknown access level: {access}. The levels are {levels}.") from None
    clients = [api, *others]
    repeated = sorted(name for name, count in Counter(client.name for client in clients).items() if count > 1)
    if repeated:
        raise ValueError(f"Several Pi-holes are called {', '.join(repeated)}: give each client its own name=.")
    tools = list_tools(api)
    known = sorted({tool.tags[0] for tool in tools})
    unknown = sorted(set(areas or ()) - set(known))
    if unknown:
        raise ValueError(f"Unknown areas: {', '.join(unknown)}. The areas are {', '.join(known)}.")
    if others:
        tools = _with_shared_tools(tools, list_tools(SeveralPiHoles(*clients)))
    kept = [tool for tool in tools if _serves(tool, areas, access)]
    names = {tool.name for tool in kept}
    instructions = _INSTRUCTIONS
    if "insights_combined_stats" in names:
        instructions += _COMBINED_INSTRUCTIONS.format(name=api.name, others=", ".join(client.name for client in others))
    if "dns_set_blocking_on_all" in names:
        instructions += _BLOCKING_INSTRUCTIONS

    @asynccontextmanager
    async def close_clients(server: FastMCP) -> AsyncGenerator[None]:
        # Each closes, logging out, even if another fails to.
        async with AsyncExitStack() as stack:
            for client in clients:
                stack.push_async_callback(client.aclose)
            yield

    tools_served = [fastmcp_tool(tool) for tool in kept]
    return FastMCP(
        "gravitywell", instructions=instructions, version=__version__, tools=tools_served, lifespan=close_clients
    )
