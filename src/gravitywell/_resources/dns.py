"""The DNS control endpoints, under `/dns`."""

from typing import Annotated, TypedDict

from clientx import ArgumentError, AsyncResource, Json, Resource, method
from clientx.tools import tool
from pydantic import Field

from gravitywell.models import BlockingResponse


class _Scope(TypedDict, total=False):
    client: str
    group: str


def blocking_scope(client: str | None, group: str | None) -> _Scope:
    """Return the scope to send, or raise `ArgumentError` if both are given.

    It leaves out the one that's `None`, as Pi-hole refuses a `null`.
    """
    if client is not None and group is not None:
        raise ArgumentError("Give `client` or `group`, not both.", parameter="group")
    if client is not None:
        return {"client": client}
    return {} if group is None else {"group": group}


def _one_scope(client: str | None, group: str | None) -> _Scope:
    """Return the scope to send, or raise `ArgumentError` without one.

    Without a scope, Pi-hole would end the global timer early, which switches
    blocking for everyone.
    """
    if client is None and group is None:
        raise ArgumentError("Give the `client` or the `group` to reset.", parameter="client")
    return blocking_scope(client, group)


class Dns(Resource, prefix="/dns", tags=["dns"]):
    """Control the Pi-hole's blocking."""

    @method.get("/blocking")
    def blocking(self) -> BlockingResponse:
        """Fetch whether the Pi-hole is blocking ads and trackers right now.

        Use it to check the status before turning blocking on or off, or to
        see how long a temporary change has left: `timer` counts the seconds
        until the status switches back. `overrides` lists the clients and
        groups with a status of their own, and `allowances` the domains let
        through for one client. It changes nothing.
        """
        ...

    # The raw request for the tools below. A scope that's `None` must be left
    # out, not passed: ClientX would send `null`, which Pi-hole refuses.
    @method.post("/blocking")
    def _set_blocking(
        self,
        blocking: Annotated[bool | None, Json()],
        timer: Annotated[float | None, Json(gt=0)] = None,
        client: Annotated[str | None, Json()] = None,
        group: Annotated[str | None, Json()] = None,
        domain: Annotated[str | None, Json()] = None,
    ) -> BlockingResponse: ...

    @tool(destructive=True, idempotent=True)
    def set_blocking(
        self,
        blocking: bool,
        timer: Annotated[float | None, Field(gt=0)] = None,
        client: str | None = None,
        group: str | None = None,
    ) -> BlockingResponse:
        """Turn blocking of ads and trackers on or off, for all or for some.

        The change applies right away to every device that uses the Pi-hole
        for DNS, or only to `client` or `group`. With `timer`, the Pi-hole
        switches back on its own after that many seconds, such as
        `blocking=false, timer=300` to pause blocking for five minutes.
        Without it, a change for every device is permanent and cancels any
        running timer, and one for a client or group lasts until it's reset or
        FTL restarts. A restart of FTL ends every timed change too.

        A client's own status wins over its groups', and a group's over the
        Pi-hole's. But while blocking is off for every device without a timer,
        turning it on for a client or group has no effect. To let a client
        reach one domain only, use the allow domain tool. Returns the new
        status. A Pi-hole answers with an error (404) for a client or group it
        doesn't know, and with an error if its DNS server isn't running.

        Args:
            blocking: `true` to block ads and trackers, `false` to let every
                domain through.
            timer: Seconds until the change ends, more than 0, such as `300`
                for five minutes. Leave it out for a change without an end.
            client: The one client to change: an IP address the Pi-hole has
                seen, such as `192.168.1.50`, or a client configured on it,
                exactly as configured, such as `192.168.1.48/29` or a MAC
                address. Leave it out for every device.
            group: The name of the one group to change, such as `Kids`. Give
                `client` or `group`, not both.
        """
        return self._set_blocking(blocking, timer, **blocking_scope(client, group))

    @tool(destructive=True, idempotent=True)
    def reset_blocking(self, client: str | None = None, group: str | None = None) -> BlockingResponse:
        """Make a client or group follow the Pi-hole's own blocking again.

        Use it to end a change that the set blocking tool made for one client
        or group, before its timer ends or when it has none. It doesn't change
        blocking for every device. Without such a change, it does nothing.
        Returns the new status. A Pi-hole answers with an error (404) for a
        client or group it doesn't know.

        Args:
            client: The client, as the blocking status lists it in
                `overrides`, such as `192.168.1.50`.
            group: The group's name, such as `Kids`. Give `client` or `group`,
                not both.
        """
        return self._set_blocking(None, **_one_scope(client, group))

    @tool(destructive=True, idempotent=True)
    def allow_domain(self, domain: str, client: str, timer: Annotated[float, Field(gt=0)]) -> BlockingResponse:
        """Let one client reach one blocked domain for a while.

        Use it when a device needs a blocked domain for a short time. For a
        lasting exception, or one for every device, add an allow rule instead.
        It covers that exact domain, not its subdomains, and ends when `timer`
        does or when FTL restarts. Allowing it again restarts the timer.
        Returns the new status, with the domain in `allowances`. A Pi-hole
        answers with an error (404) if it hasn't seen a query from the client,
        or one for the domain: have the device try the domain first.

        Args:
            domain: The domain, such as `example.com`.
            client: The client's IP address, such as `192.168.1.50`. A subnet,
                MAC address or hostname doesn't work here.
            timer: Seconds to allow it for, more than 0, such as `600` for ten
                minutes.
        """
        return self._set_blocking(False, timer, client=client, domain=domain)

    @tool(destructive=True, idempotent=True)
    def cancel_allowed_domain(self, domain: str, client: str) -> BlockingResponse:
        """Stop letting one client reach a domain, before its timer ends.

        Use it to end what the allow domain tool started. It doesn't change
        allow rules. If the domain isn't allowed for the client, it does
        nothing. Returns the new status. A Pi-hole answers with an error (404)
        for a client or domain it hasn't seen in a query.

        Args:
            domain: The domain, as the blocking status lists it in
                `allowances`, such as `example.com`.
            client: The client's IP address, such as `192.168.1.50`.
        """
        return self._set_blocking(None, client=client, domain=domain)


class AsyncDns(AsyncResource, prefix="/dns", tags=["dns"]):
    """Control the Pi-hole's blocking."""

    @method.get("/blocking")
    async def blocking(self) -> BlockingResponse:
        """Fetch whether the Pi-hole is blocking ads and trackers right now.

        Use it to check the status before turning blocking on or off, or to
        see how long a temporary change has left: `timer` counts the seconds
        until the status switches back. `overrides` lists the clients and
        groups with a status of their own, and `allowances` the domains let
        through for one client. It changes nothing.
        """
        ...

    # The raw request for the tools below. A scope that's `None` must be left
    # out, not passed: ClientX would send `null`, which Pi-hole refuses.
    @method.post("/blocking")
    async def _set_blocking(
        self,
        blocking: Annotated[bool | None, Json()],
        timer: Annotated[float | None, Json(gt=0)] = None,
        client: Annotated[str | None, Json()] = None,
        group: Annotated[str | None, Json()] = None,
        domain: Annotated[str | None, Json()] = None,
    ) -> BlockingResponse: ...

    @tool(destructive=True, idempotent=True)
    async def set_blocking(
        self,
        blocking: bool,
        timer: Annotated[float | None, Field(gt=0)] = None,
        client: str | None = None,
        group: str | None = None,
    ) -> BlockingResponse:
        """Turn blocking of ads and trackers on or off, for all or for some.

        The change applies right away to every device that uses the Pi-hole
        for DNS, or only to `client` or `group`. With `timer`, the Pi-hole
        switches back on its own after that many seconds, such as
        `blocking=false, timer=300` to pause blocking for five minutes.
        Without it, a change for every device is permanent and cancels any
        running timer, and one for a client or group lasts until it's reset or
        FTL restarts. A restart of FTL ends every timed change too.

        A client's own status wins over its groups', and a group's over the
        Pi-hole's. But while blocking is off for every device without a timer,
        turning it on for a client or group has no effect. To let a client
        reach one domain only, use the allow domain tool. Returns the new
        status. A Pi-hole answers with an error (404) for a client or group it
        doesn't know, and with an error if its DNS server isn't running.

        Args:
            blocking: `true` to block ads and trackers, `false` to let every
                domain through.
            timer: Seconds until the change ends, more than 0, such as `300`
                for five minutes. Leave it out for a change without an end.
            client: The one client to change: an IP address the Pi-hole has
                seen, such as `192.168.1.50`, or a client configured on it,
                exactly as configured, such as `192.168.1.48/29` or a MAC
                address. Leave it out for every device.
            group: The name of the one group to change, such as `Kids`. Give
                `client` or `group`, not both.
        """
        return await self._set_blocking(blocking, timer, **blocking_scope(client, group))

    @tool(destructive=True, idempotent=True)
    async def reset_blocking(self, client: str | None = None, group: str | None = None) -> BlockingResponse:
        """Make a client or group follow the Pi-hole's own blocking again.

        Use it to end a change that the set blocking tool made for one client
        or group, before its timer ends or when it has none. It doesn't change
        blocking for every device. Without such a change, it does nothing.
        Returns the new status. A Pi-hole answers with an error (404) for a
        client or group it doesn't know.

        Args:
            client: The client, as the blocking status lists it in
                `overrides`, such as `192.168.1.50`.
            group: The group's name, such as `Kids`. Give `client` or `group`,
                not both.
        """
        return await self._set_blocking(None, **_one_scope(client, group))

    @tool(destructive=True, idempotent=True)
    async def allow_domain(self, domain: str, client: str, timer: Annotated[float, Field(gt=0)]) -> BlockingResponse:
        """Let one client reach one blocked domain for a while.

        Use it when a device needs a blocked domain for a short time. For a
        lasting exception, or one for every device, add an allow rule instead.
        It covers that exact domain, not its subdomains, and ends when `timer`
        does or when FTL restarts. Allowing it again restarts the timer.
        Returns the new status, with the domain in `allowances`. A Pi-hole
        answers with an error (404) if it hasn't seen a query from the client,
        or one for the domain: have the device try the domain first.

        Args:
            domain: The domain, such as `example.com`.
            client: The client's IP address, such as `192.168.1.50`. A subnet,
                MAC address or hostname doesn't work here.
            timer: Seconds to allow it for, more than 0, such as `600` for ten
                minutes.
        """
        return await self._set_blocking(False, timer, client=client, domain=domain)

    @tool(destructive=True, idempotent=True)
    async def cancel_allowed_domain(self, domain: str, client: str) -> BlockingResponse:
        """Stop letting one client reach a domain, before its timer ends.

        Use it to end what the allow domain tool started. It doesn't change
        allow rules. If the domain isn't allowed for the client, it does
        nothing. Returns the new status. A Pi-hole answers with an error (404)
        for a client or domain it hasn't seen in a query.

        Args:
            domain: The domain, as the blocking status lists it in
                `allowances`, such as `example.com`.
            client: The client's IP address, such as `192.168.1.50`.
        """
        return await self._set_blocking(None, client=client, domain=domain)
