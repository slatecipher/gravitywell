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
rule, and `Access.DESTRUCTIVE` adds the rest, and `replicate_to_secondary` when
given a secondary. It needs the `mcp` extra:
`pip install "gravitywell[mcp]"`.
"""

from collections.abc import AsyncGenerator, Collection
from contextlib import AsyncExitStack, asynccontextmanager
from enum import StrEnum
from typing import Annotated

from clientx.fastmcp import fastmcp_tool
from clientx.tools import Tool, list_tools
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.tools import Tool as FastMCPTool
from httpx2 import HTTPStatusError, RequestError
from mcp_types import ToolAnnotations
from pydantic import Field

from gravitywell import AsyncPiHole, __version__, areplicate
from gravitywell.models import ReplicationReport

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


# The area, and tag, of the tool that replicates the Pi-hole onto a secondary.
_REPLICATE = "replicate"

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

_REPLICATE_INSTRUCTIONS = """\
- This Pi-hole is the primary of two. Make changes here, then call \
`replicate_to_secondary` when the user asks to sync the Pi-holes, so devices \
that use the secondary get the same answers.
"""

_REPLICATE_DESCRIPTION = """\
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


def _serves_replicate(areas: Collection[str] | None, access: Access) -> bool:
    """Whether the server serves `replicate_to_secondary`, given a secondary.

    It's destructive, as it overwrites the secondary, and in its own area.
    """
    return access is Access.DESTRUCTIVE and _chosen(_REPLICATE, areas)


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
        description=_REPLICATE_DESCRIPTION,
        tags={_REPLICATE},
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
) -> FastMCP:
    """Build an MCP server with `api`'s AI tools.

    It registers the tools of the areas named, or of every area, that `access`
    allows. With a `secondary` and `Access.DESTRUCTIVE`, it also registers
    `replicate_to_secondary`, in the `replicate` area, which copies `api`'s
    rules, lists and DNS settings to the secondary when called. The server
    closes the clients, logging out, when it stops.

    Args:
        api: The client the tools call the Pi-hole through: the primary, when
            there's a secondary.
        secondary: A client for a secondary Pi-hole to replicate `api` onto.
        areas: API areas, such as `stats` and `queries`: the first part of a
            tool's name, and its tag. Every area by default.
        access: What the tools may do: the read-only tools by default. Its
            value, such as `"write"`, works too.

    Raises:
        ValueError: If an area isn't one of gravitywell's, or `access` isn't
            an access level.
    """
    try:
        access = Access(access)
    except ValueError:
        levels = ", ".join(level.value for level in Access)
        raise ValueError(f"Unknown access level: {access}. The levels are {levels}.") from None
    tools = list_tools(api)
    known = sorted({tool.tags[0] for tool in tools} | {_REPLICATE})
    unknown = sorted(set(areas or ()) - set(known))
    if unknown:
        raise ValueError(f"Unknown areas: {', '.join(unknown)}. The areas are {', '.join(known)}.")
    served = [fastmcp_tool(tool) for tool in tools if _serves(tool, areas, access)]
    instructions = _INSTRUCTIONS
    if secondary is not None and _serves_replicate(areas, access):
        served.append(_replicate_tool(api, secondary))
        instructions += _REPLICATE_INSTRUCTIONS
    clients = [api] if secondary is None else [api, secondary]

    @asynccontextmanager
    async def close_clients(server: FastMCP) -> AsyncGenerator[None]:
        # Each closes, logging out, even if another fails to.
        async with AsyncExitStack() as stack:
            for client in clients:
                stack.push_async_callback(client.aclose)
            yield

    return FastMCP("gravitywell", instructions=instructions, version=__version__, tools=served, lifespan=close_clients)
