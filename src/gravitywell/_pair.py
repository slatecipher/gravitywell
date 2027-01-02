"""The AI tools that use a primary Pi-hole and its secondary together.

A client's tools reach one Pi-hole, so these are on a ClientX tool set, which
holds both clients. The MCP server serves them with a secondary:

    tools = list_tools(api) + list_tools(PiHolePair(api, secondary))
"""

from http import HTTPStatus
from typing import Annotated, Literal

import anyio
from clientx.tools import AsyncToolSet, ToolError, tool
from httpx2 import HTTPStatusError, RequestError
from pydantic import Field

from gravitywell._client import AsyncPiHole
from gravitywell._combine import acombine_stats, reason
from gravitywell._resources.dns import blocking_scope
from gravitywell.models import (
    BlockingFailure,
    BlockingResponse,
    BothBlocking,
    CombinedStats,
    PiHoleBlocking,
)

_COMBINED = "insights_combined_stats"
_BLOCKING = "dns_set_blocking_on_both"

type _Role = Literal["primary", "secondary"]
_ROLES: tuple[_Role, _Role] = ("primary", "secondary")


def _blocking_reason(error: HTTPStatusError | RequestError, scope: str | None) -> str:
    """Say why blocking didn't change, as `reason` does.

    For a change to one client or group, which `scope` names, Pi-hole answers
    404 when it doesn't know it.
    """
    if scope is not None and isinstance(error, HTTPStatusError) and error.response.status_code == HTTPStatus.NOT_FOUND:
        return f"doesn't know that {scope}"
    return reason(error)


class PiHolePair(AsyncToolSet):
    """The tools for a primary Pi-hole and its secondary.

    Their errors are written for the model, as ClientX's are, and name a
    Pi-hole by its role, never its URL.
    """

    def __init__(self, primary: AsyncPiHole, secondary: AsyncPiHole) -> None:
        self.primary = primary
        self.secondary = secondary

    @tool(read_only=True, idempotent=True, tags=["insights"])
    async def insights_combined_stats(self) -> CombinedStats:
        """Combine both Pi-holes' last 24 hours of activity, as the network's.

        Use it for questions about the whole network, such as how many queries
        were blocked or how many devices are active: devices may use either
        Pi-hole, and the other statistics tools see this one only. It adds up
        the queries and their 10-minute history, works out the share blocked
        from the sums, and counts each device once by IP address, though it
        used both. `piholes` holds each Pi-hole's own summary, blocking status,
        messages, updates and FTL uptime in milliseconds, this Pi-hole first;
        a Pi-hole that didn't answer is in `failed` instead, and the totals
        leave it out. It changes nothing.
        """
        try:
            return await acombine_stats(self.primary, self.secondary)
        except (HTTPStatusError, RequestError) as error:
            # Raised only when neither answered: the primary's error.
            raise ToolError(f"Neither Pi-hole answered: the primary {reason(error)}.", tool=_COMBINED) from error

    @tool(destructive=True, idempotent=True, tags=["dns"])
    async def dns_set_blocking_on_both(
        self,
        blocking: bool,
        timer: Annotated[float | None, Field(gt=0)] = None,
        client: str | None = None,
        group: str | None = None,
    ) -> BothBlocking:
        """Turn blocking of ads and trackers on or off on both Pi-holes at once.

        Use it, rather than `dns_set_blocking`, when the user wants blocking
        changed for the whole network, such as pausing it everywhere, or for
        one `client` or `group` wherever it asks: devices may use either
        Pi-hole, so changing only this one leaves blocking on at the secondary.
        Both get the same change at the same time, and with `timer`, both
        switch back on their own when it ends. Without it, a change for every
        device is permanent and cancels any running timer, and one for a client
        or group lasts until FTL restarts or it's changed back with this tool.
        A Pi-hole that doesn't answer, or doesn't know the client or group, is
        in `failed`, keeping its status, and the other is still changed.

        Args:
            blocking: `true` to block ads and trackers, `false` to let every
                domain through.
            timer: Seconds until both switch back to the opposite status, more
                than 0, such as `300` for five minutes. Leave it out for a
                change without an end.
            client: The one client to change: an IP address the Pi-holes have
                seen, such as `192.168.1.50`, or a client configured on both,
                exactly as configured, such as `192.168.1.48/29` or a MAC
                address. Leave it out for every device.
            group: The name of the one group to change, such as `Kids`. Give
                `client` or `group`, not both.
        """
        # Checked before either request, so neither Pi-hole changes.
        scope = next(iter(blocking_scope(client, group)), None)
        replies: dict[_Role, BlockingResponse | HTTPStatusError | RequestError] = {}

        async def change(role: _Role, api: AsyncPiHole) -> None:
            try:
                replies[role] = await api.dns.set_blocking(blocking, timer, client, group)
            except (HTTPStatusError, RequestError) as error:
                replies[role] = error

        async with anyio.create_task_group() as tasks:
            tasks.start_soon(change, "primary", self.primary)
            tasks.start_soon(change, "secondary", self.secondary)
        primary, secondary = replies["primary"], replies["secondary"]
        if not isinstance(primary, BlockingResponse) and not isinstance(secondary, BlockingResponse):
            raise ToolError(
                f"Neither Pi-hole changed: the primary {_blocking_reason(primary, scope)}, and the secondary "
                f"{_blocking_reason(secondary, scope)}.",
                tool=_BLOCKING,
            ) from primary
        result = BothBlocking(piholes=[], failed=[])
        for role in _ROLES:
            reply = replies[role]
            if isinstance(reply, BlockingResponse):
                result.piholes.append(PiHoleBlocking(pihole=role, **reply.model_dump()))
            else:
                result.failed.append(BlockingFailure(pihole=role, error=f"It {_blocking_reason(reply, scope)}."))
        return result
