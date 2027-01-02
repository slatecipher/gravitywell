"""The AI tools that use several Pi-holes together.

A client's tools reach one Pi-hole, so these are on a ClientX tool set, which
holds every client. The MCP server serves them when it's given others:

    tools = list_tools(api) + list_tools(SeveralPiHoles(api, *others))
"""

from http import HTTPStatus
from typing import Annotated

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
    CombinedBlocking,
    CombinedStats,
    PiHoleBlocking,
)

_COMBINED = "insights_combined_stats"
_BLOCKING = "dns_set_blocking_on_all"


def _blocking_reason(error: HTTPStatusError | RequestError, scope: str | None) -> str:
    """Say why blocking didn't change, as `reason` does.

    For a change to one client or group, which `scope` names, Pi-hole answers
    404 when it doesn't know it.
    """
    if scope is not None and isinstance(error, HTTPStatusError) and error.response.status_code == HTTPStatus.NOT_FOUND:
        return f"doesn't know that {scope}"
    return reason(error)


class SeveralPiHoles(AsyncToolSet):
    """The tools for several Pi-holes, the one the server is for first.

    Their errors are written for the model, as ClientX's are, and call a
    Pi-hole by its client's `name`.
    """

    def __init__(self, *apis: AsyncPiHole) -> None:
        self.apis = apis

    @tool(read_only=True, idempotent=True, tags=["insights"])
    async def insights_combined_stats(self) -> CombinedStats:
        """Combine every Pi-hole's last 24 hours of activity, as the network's.

        Use it for questions about the whole network, such as how many queries
        were blocked or how many devices are active: devices may use any of
        them, and the other statistics tools see this one only. It adds up
        the queries and their 10-minute history, works out the share blocked
        from the sums, and counts each device once by IP address, though it
        used several. `piholes` holds each Pi-hole's own summary, blocking
        status, messages, updates and FTL uptime in milliseconds, this Pi-hole
        first; a Pi-hole that didn't answer is in `failed` instead, and the
        totals leave it out. It changes nothing.
        """
        try:
            return await acombine_stats(*self.apis)
        except (HTTPStatusError, RequestError) as error:
            # Raised only when none answered: the first one's error.
            raise ToolError(f"No Pi-hole answered: {self.apis[0].name} {reason(error)}.", tool=_COMBINED) from error

    @tool(destructive=True, idempotent=True, tags=["dns"])
    async def dns_set_blocking_on_all(
        self,
        blocking: bool,
        timer: Annotated[float | None, Field(gt=0)] = None,
        client: str | None = None,
        group: str | None = None,
    ) -> CombinedBlocking:
        """Turn blocking of ads and trackers on or off on every Pi-hole at once.

        Use it, rather than `dns_set_blocking`, when the user wants blocking
        changed for the whole network, such as pausing it everywhere, or for
        one `client` or `group` wherever it asks: devices may use any of the
        Pi-holes, so changing only this one leaves blocking on at the others.
        All get the same change at the same time, and with `timer`, all
        switch back on their own when it ends. Without it, a change for every
        device is permanent and cancels any running timer, and one for a client
        or group lasts until FTL restarts or it's changed back with this tool.
        A Pi-hole that doesn't answer, or doesn't know the client or group, is
        in `failed`, keeping its status, and the others are still changed.

        Args:
            blocking: `true` to block ads and trackers, `false` to let every
                domain through.
            timer: Seconds until all switch back to the opposite status, more
                than 0, such as `300` for five minutes. Leave it out for a
                change without an end.
            client: The one client to change: an IP address the Pi-holes have
                seen, such as `192.168.1.50`, or a client configured on each,
                exactly as configured, such as `192.168.1.48/29` or a MAC
                address. Leave it out for every device.
            group: The name of the one group to change, such as `Kids`. Give
                `client` or `group`, not both.
        """
        # Checked before any request, so no Pi-hole changes.
        scope = next(iter(blocking_scope(client, group)), None)
        replies: dict[int, BlockingResponse | HTTPStatusError | RequestError] = {}

        async def change(index: int, api: AsyncPiHole) -> None:
            try:
                replies[index] = await api.dns.set_blocking(blocking, timer, client, group)
            except (HTTPStatusError, RequestError) as error:
                replies[index] = error

        async with anyio.create_task_group() as tasks:
            for index, api in enumerate(self.apis):
                tasks.start_soon(change, index, api)
        result = CombinedBlocking(piholes=[], failed=[])
        reasons: list[str] = []
        for index, api in enumerate(self.apis):
            reply = replies[index]
            if isinstance(reply, BlockingResponse):
                result.piholes.append(PiHoleBlocking(name=api.name, **reply.model_dump()))
            else:
                why = _blocking_reason(reply, scope)
                reasons.append(f"{api.name} {why}")
                result.failed.append(BlockingFailure(name=api.name, error=f"It {why}."))
        if not result.piholes:
            raise ToolError(f"No Pi-hole changed: {'; '.join(reasons)}.", tool=_BLOCKING)
        return result
