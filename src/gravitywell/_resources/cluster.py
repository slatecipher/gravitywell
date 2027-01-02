"""The cluster endpoints, under `/cluster`: Pi-holes that share settings.

`create`, `join` and `leave` are plain methods over private endpoints, so none
is an AI tool: joining takes another Pi-hole's password, and leaving can hand
DHCP to another node. `/cluster/enroll` isn't wrapped, as it answers with the
cluster's secret, nor are `/cluster/lists` and `/cluster/leases`, which the
nodes copy from each other.
"""

import re
from typing import Annotated, Any

from clientx import ArgumentError, AsyncResource, Json, Resource, Response, method

from gravitywell._resources.config import AsyncConfig, Config
from gravitywell.models import ClusterStatusResponse, DiscoveredNodesResponse, LeaveClusterResponse

# What `gravitywell trust` prints before a pin, which Pi-hole doesn't take.
_PIN_PREFIX = re.compile(r"^sha256//?", re.IGNORECASE)


def _decode_state(response: Response) -> tuple[bool, bool]:
    """Return whether clustering is on, and whether this client uses HTTPS."""
    body: dict[str, Any] = response.json()
    return body["cluster"]["enabled"], response.url.scheme == "https"


def _check_create(state: tuple[bool, bool]) -> None:
    """Raise `ArgumentError` if the Pi-hole is in a cluster already.

    Creating one would replace its member list, which the other nodes take.
    """
    enabled, _ = state
    if enabled:
        raise ArgumentError("This Pi-hole is in a cluster already: leave that one first.", parameter="url")


def _check_join(state: tuple[bool, bool]) -> None:
    """Raise `ArgumentError` if the client doesn't use HTTPS.

    The Pi-hole refuses it too, but only once the password has been sent.
    """
    _, encrypted = state
    if not encrypted:
        raise ArgumentError(
            "Joining sends the other Pi-hole's password, so connect this client with an `https://` URL.",
            parameter="password",
        )


def _join_body(url: str, password: str, pin: str | None, totp: str | None, own_url: str | None) -> dict[str, str]:
    fields = {
        "url": url,
        "password": password,
        "pin": None if pin is None else _PIN_PREFIX.sub("", pin.strip()),
        "totp": totp,
        "self": own_url,
    }
    return {name: value for name, value in fields.items() if value is not None}


class Cluster(Resource, prefix="/cluster", tags=["cluster"]):
    """The cluster the Pi-hole shares its settings and lists with."""

    # The client's resource `create` changes the settings through.
    config: Config

    # Raw requests for the methods below. ClientX leaves private names out of
    # AI tools.
    @method.get("/status", decoder=_decode_state)
    def _state(self) -> tuple[bool, bool]: ...

    @method.post("/join")
    def _join(self, body: Annotated[dict[str, str], Json()]) -> None: ...

    @method.post("/leave")
    def _leave(self, body: Annotated[dict[str, str], Json()]) -> LeaveClusterResponse: ...

    @method.get("/status")
    def status(self) -> ClusterStatusResponse:
        """Fetch the state of the Pi-hole's cluster, and of each Pi-hole in it.

        A cluster is a few Pi-holes that keep their settings and lists the
        same. Use it to check that each one is reachable and answers DNS, and
        for the reason if not. It's how this Pi-hole sees the others, as of its
        last check, seconds ago: right after FTL restarts, it may not have
        reached them yet. Outside a cluster, `enabled` is false and `peers` is
        empty. It changes nothing.
        """
        ...

    @method.get("/discover")
    def discover(self) -> DiscoveredNodesResponse:
        """Find the clustered Pi-holes on the Pi-hole's own network.

        Use it to find a cluster to join. Only Pi-holes with clustering on
        answer, and only from the same network segment. It takes about two
        seconds, and changes nothing. For the cluster this Pi-hole is in, use
        the cluster status.
        """
        ...

    def create(self, url: str) -> None:
        """Start a cluster with this Pi-hole as its only member.

        Other Pi-holes can then join it. FTL restarts to apply it, so DNS and
        the API pause for a few seconds. Not an AI tool. With an application
        password, it answers with an error (403) unless the Pi-hole's
        `webserver.api.app_sudo` setting is on.

        Args:
            url: This Pi-hole's own `https://` URL, as the others reach it,
                such as `https://192.168.1.2`.

        Raises:
            ArgumentError: If the Pi-hole is in a cluster already.
        """
        _check_create(self._state())
        self.config.update_unchecked({"cluster.members": [url], "cluster.enabled": True})

    def join(
        self, url: str, password: str, *, pin: str | None = None, totp: str | None = None, own_url: str | None = None
    ) -> None:
        """Join another Pi-hole's cluster, which replaces this one's settings.

        The cluster's settings, groups, lists, domain rules and clients replace
        this Pi-hole's own, so back it up first. FTL restarts, so DNS and the
        API pause for a few seconds. Both Pi-holes need HTTPS, and this client
        a session made with the web interface password: with an application
        password, it answers with an error (403). The Pi-hole answers with an
        error (400) if it can't join, such as for a wrong password or pin. Not
        an AI tool, as it takes a password.

        Args:
            url: The `https://` URL of a Pi-hole in the cluster, such as
                `https://192.168.1.2`.
            password: That Pi-hole's web interface password.
            pin: The pin of that Pi-hole's certificate, as its cluster status
                or `gravitywell trust` shows it. Needed unless this Pi-hole's
                `cluster.tls.ca` setting names the authority that signed it.
            totp: That Pi-hole's current two-factor code, if it asks for one.
            own_url: This Pi-hole's URL, as the others reach it. By default,
                the address that the other Pi-hole sees it connect from.

        Raises:
            ArgumentError: If this client's own URL isn't `https://`, before
                the password is sent.
        """
        _check_join(self._state())
        self._join(_join_body(url, password, pin, totp, own_url))

    def leave(self) -> LeaveClusterResponse:
        """Take this Pi-hole out of its cluster.

        It tells the others first, and hands DHCP over if it serves it. It
        keeps the settings and lists it has. FTL restarts, so DNS and the API
        pause for a few seconds. It needs a session made with the web interface
        password: with an application password, it answers with an error (403).
        A Pi-hole that isn't in a cluster answers with an error (400). Not an
        AI tool.

        Returns:
            Whether FTL restarts, and whether the others know.
        """
        return self._leave({})


class AsyncCluster(AsyncResource, prefix="/cluster", tags=["cluster"]):
    """The cluster the Pi-hole shares its settings and lists with."""

    # The client's resource `create` changes the settings through.
    config: AsyncConfig

    # Raw requests for the methods below. ClientX leaves private names out of
    # AI tools.
    @method.get("/status", decoder=_decode_state)
    async def _state(self) -> tuple[bool, bool]: ...

    @method.post("/join")
    async def _join(self, body: Annotated[dict[str, str], Json()]) -> None: ...

    @method.post("/leave")
    async def _leave(self, body: Annotated[dict[str, str], Json()]) -> LeaveClusterResponse: ...

    @method.get("/status")
    async def status(self) -> ClusterStatusResponse:
        """Fetch the state of the Pi-hole's cluster, and of each Pi-hole in it.

        A cluster is a few Pi-holes that keep their settings and lists the
        same. Use it to check that each one is reachable and answers DNS, and
        for the reason if not. It's how this Pi-hole sees the others, as of its
        last check, seconds ago: right after FTL restarts, it may not have
        reached them yet. Outside a cluster, `enabled` is false and `peers` is
        empty. It changes nothing.
        """
        ...

    @method.get("/discover")
    async def discover(self) -> DiscoveredNodesResponse:
        """Find the clustered Pi-holes on the Pi-hole's own network.

        Use it to find a cluster to join. Only Pi-holes with clustering on
        answer, and only from the same network segment. It takes about two
        seconds, and changes nothing. For the cluster this Pi-hole is in, use
        the cluster status.
        """
        ...

    async def create(self, url: str) -> None:
        """Start a cluster with this Pi-hole as its only member.

        Other Pi-holes can then join it. FTL restarts to apply it, so DNS and
        the API pause for a few seconds. Not an AI tool. With an application
        password, it answers with an error (403) unless the Pi-hole's
        `webserver.api.app_sudo` setting is on.

        Args:
            url: This Pi-hole's own `https://` URL, as the others reach it,
                such as `https://192.168.1.2`.

        Raises:
            ArgumentError: If the Pi-hole is in a cluster already.
        """
        _check_create(await self._state())
        await self.config.update_unchecked({"cluster.members": [url], "cluster.enabled": True})

    async def join(
        self, url: str, password: str, *, pin: str | None = None, totp: str | None = None, own_url: str | None = None
    ) -> None:
        """Join another Pi-hole's cluster, which replaces this one's settings.

        The cluster's settings, groups, lists, domain rules and clients replace
        this Pi-hole's own, so back it up first. FTL restarts, so DNS and the
        API pause for a few seconds. Both Pi-holes need HTTPS, and this client
        a session made with the web interface password: with an application
        password, it answers with an error (403). The Pi-hole answers with an
        error (400) if it can't join, such as for a wrong password or pin. Not
        an AI tool, as it takes a password.

        Args:
            url: The `https://` URL of a Pi-hole in the cluster, such as
                `https://192.168.1.2`.
            password: That Pi-hole's web interface password.
            pin: The pin of that Pi-hole's certificate, as its cluster status
                or `gravitywell trust` shows it. Needed unless this Pi-hole's
                `cluster.tls.ca` setting names the authority that signed it.
            totp: That Pi-hole's current two-factor code, if it asks for one.
            own_url: This Pi-hole's URL, as the others reach it. By default,
                the address that the other Pi-hole sees it connect from.

        Raises:
            ArgumentError: If this client's own URL isn't `https://`, before
                the password is sent.
        """
        _check_join(await self._state())
        await self._join(_join_body(url, password, pin, totp, own_url))

    async def leave(self) -> LeaveClusterResponse:
        """Take this Pi-hole out of its cluster.

        It tells the others first, and hands DHCP over if it serves it. It
        keeps the settings and lists it has. FTL restarts, so DNS and the API
        pause for a few seconds. It needs a session made with the web interface
        password: with an application password, it answers with an error (403).
        A Pi-hole that isn't in a cluster answers with an error (400). Not an
        AI tool.

        Returns:
            Whether FTL restarts, and whether the others know.
        """
        return await self._leave({})
