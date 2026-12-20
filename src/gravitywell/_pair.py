"""The AI tools that use a primary Pi-hole and its secondary together.

A client's tools reach one Pi-hole, so these are on a ClientX tool set, which
holds both clients. The MCP server serves them with a secondary:

    tools = list_tools(api) + list_tools(PiHolePair(api, secondary))
"""

from typing import Annotated, Literal

import anyio
from clientx.tools import AsyncToolSet, ToolError, tool
from httpx2 import HTTPStatusError, RequestError
from pydantic import Field

from gravitywell._client import AsyncPiHole
from gravitywell._combine import acombine_stats, reason
from gravitywell._replicate import areplicate
from gravitywell.models import (
    BlockingFailure,
    BlockingResponse,
    BothBlocking,
    CombinedStats,
    PiHoleBlocking,
    ReplicationReport,
)

_COMBINED = "insights_combined_stats"
_BLOCKING = "dns_set_blocking_on_both"

type _Role = Literal["primary", "secondary"]
_ROLES: tuple[_Role, _Role] = ("primary", "secondary")
_REPLICATE = "replicate_to_secondary"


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
        self, blocking: bool, timer: Annotated[float | None, Field(gt=0)] = None
    ) -> BothBlocking:
        """Turn blocking of ads and trackers on or off on both Pi-holes at once.

        Use it, rather than `dns_set_blocking`, when the user wants blocking
        changed for the whole network, such as pausing it everywhere: devices
        may use either Pi-hole, so changing only this one leaves blocking on
        for those that use the secondary. Both get the same change at the same
        time, and with `timer`, both switch back on their own when it ends;
        without it, the change is permanent and cancels any running timer. A
        Pi-hole that doesn't answer is in `failed`, keeping its status, and
        the other is still changed.

        Args:
            blocking: `true` to block ads and trackers, `false` to let every
                domain through.
            timer: Seconds until both switch back to the opposite status, more
                than 0, such as `300` for five minutes. Leave it out for a
                permanent change.
        """
        replies: dict[_Role, BlockingResponse | HTTPStatusError | RequestError] = {}

        async def change(role: _Role, api: AsyncPiHole) -> None:
            try:
                replies[role] = await api.dns.set_blocking(blocking, timer)
            except (HTTPStatusError, RequestError) as error:
                replies[role] = error

        async with anyio.create_task_group() as group:
            group.start_soon(change, "primary", self.primary)
            group.start_soon(change, "secondary", self.secondary)
        primary, secondary = replies["primary"], replies["secondary"]
        if not isinstance(primary, BlockingResponse) and not isinstance(secondary, BlockingResponse):
            raise ToolError(
                f"Neither Pi-hole changed: the primary {reason(primary)}, and the secondary {reason(secondary)}.",
                tool=_BLOCKING,
            ) from primary
        result = BothBlocking(piholes=[], failed=[])
        for role in _ROLES:
            reply = replies[role]
            if isinstance(reply, BlockingResponse):
                result.piholes.append(PiHoleBlocking(pihole=role, blocking=reply.blocking, timer=reply.timer))
            else:
                result.failed.append(BlockingFailure(pihole=role, error=f"It {reason(reply)}."))
        return result

    @tool(destructive=True, idempotent=True, tags=["replicate"])
    async def replicate_to_secondary(self, update_gravity: bool = True) -> ReplicationReport:
        """Copy this Pi-hole's rules, lists and DNS settings to the secondary.

        Use it when the user asks to sync the Pi-holes, such as after changing
        this Pi-hole's domain rules, lists, groups, clients or DNS settings. It
        copies them as they are now: the secondary doesn't follow later
        changes, so call it again after them. It replaces the secondary's
        groups, lists, domain rules and clients with this Pi-hole's, and sets
        its `dns`, `resolver` and `database` settings, such as local DNS
        records and upstreams, to this Pi-hole's. The secondary keeps its own
        passwords, web server, DHCP and NTP settings, the interface, port,
        listening mode and reply addresses of its DNS server, and settings an
        environment variable sets there, which the result lists as skipped. It
        never changes this Pi-hole. The secondary's DNS pauses for a few
        seconds while FTL restarts, and the gravity update takes up to a few
        minutes. With application passwords, both Pi-holes need
        `webserver.api.app_sudo` on, or it fails with an error (403).

        Args:
            update_gravity: Whether to update the secondary's gravity
                afterwards, so lists it didn't have take effect. Without it,
                they block nothing there until its next update.
        """
        try:
            return await areplicate(self.primary, self.secondary, update_gravity=update_gravity)
        except HTTPStatusError as error:
            status = error.response.status_code
            if status == 403:
                raise ToolError(
                    f"The {self._which(error)} Pi-hole refused it (403). With application passwords, both Pi-holes "
                    "need `webserver.api.app_sudo` on.",
                    tool=_REPLICATE,
                ) from error
            raise ToolError(
                f"The {self._which(error)} Pi-hole answered with an error ({status}).", tool=_REPLICATE
            ) from error
        except RequestError as error:
            raise ToolError(
                f"Couldn't reach the {self._which(error)} Pi-hole ({type(error).__name__}).", tool=_REPLICATE
            ) from error
        except TimeoutError as error:
            raise ToolError(str(error), tool=_REPLICATE) from error

    def _which(self, error: HTTPStatusError | RequestError) -> str:
        return "secondary" if error.request.url.host == self.secondary.base_url.host else "primary"
