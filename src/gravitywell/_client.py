"""The Pi-hole clients.

`PiHole` and `AsyncPiHole` mount one resource per API area, `insights` first,
so its tools lead `list_tools`. They take only what a Pi-hole needs: the URL,
a required `auth=`, `name=`, `verify=` and `transport=`.

- The base URL's path is set to `/api`, so callers pass the Pi-hole's URL with
  or without it, and resource prefixes are relative to `/api`.
- httpx2's `__exit__` doesn't call `close()`, nor `__aexit__` `aclose()`, so
  the clients override all four, to log out.
"""

import ssl
from types import TracebackType
from typing import Any, cast

from clientx import AsyncClientX, ClientX
from httpx2 import URL, AsyncBaseTransport, BaseTransport

from gravitywell._auth import PiHoleAuth
from gravitywell._resources.action import Action, AsyncAction
from gravitywell._resources.auth import AsyncSessions, Sessions
from gravitywell._resources.clients import AsyncClients, Clients
from gravitywell._resources.cluster import AsyncCluster, Cluster
from gravitywell._resources.config import AsyncConfig, Config
from gravitywell._resources.dhcp import AsyncDhcp, Dhcp
from gravitywell._resources.dns import AsyncDns, Dns
from gravitywell._resources.domains import AsyncDomains, Domains
from gravitywell._resources.groups import AsyncGroups, Groups
from gravitywell._resources.history import AsyncHistory, History
from gravitywell._resources.info import AsyncInfo, Info
from gravitywell._resources.insights import AsyncInsights, Insights
from gravitywell._resources.lists import AsyncLists, Lists
from gravitywell._resources.logs import AsyncLogs, Logs
from gravitywell._resources.network import AsyncNetwork, Network
from gravitywell._resources.padd import AsyncPadd, Padd
from gravitywell._resources.queries import AsyncQueries, Queries
from gravitywell._resources.search import AsyncSearch, Search
from gravitywell._resources.stats import AsyncStats, Stats
from gravitywell._resources.teleporter import AsyncTeleporter, Teleporter
from gravitywell._version import __version__
from gravitywell.models import ErrorResponse

# httpx2's `__exit__` doesn't call `close()`, nor `__aexit__` `aclose()`, so
# the clients override all four to log out of a `PiHoleAuth` session.


class _BasePiHole[TransportT: BaseTransport | AsyncBaseTransport]:
    """The constructor `PiHole` and `AsyncPiHole` share, which requires `auth`.

    `TransportT` is the client's kind of transport, sync or async.
    """

    name: str

    def __init__(
        self,
        base_url: URL | str,
        *,
        auth: PiHoleAuth,
        name: str | None = None,
        verify: ssl.SSLContext | bool = True,
        transport: TransportT | None = None,
    ) -> None:
        """Create a client for the Pi-hole at `base_url`.

        A client sends requests to the Pi-hole's REST API and turns the
        replies into Pydantic models. Its attributes group the endpoints by
        API area, such as `api.info`, and each endpoint returns a model of its
        whole response body, from `gravitywell.models`. A 4xx or 5xx response
        raises `clientx.StatusError`, an `httpx2.HTTPStatusError`, whose
        `body` is the Pi-hole's `ErrorResponse`, or `None` for a body that
        isn't one, such as a proxy's.

        It's an `httpx2.Client`, or an `httpx2.AsyncClient` for `AsyncPiHole`,
        built with ClientX. It logs in on its first request and reuses that
        session. Close it when you're done, by leaving its `with` block or
        calling `close()` (`aclose()` when async), to log out: a Pi-hole
        allows only a few sessions at a time.

        Args:
            base_url: The Pi-hole's URL, such as `http://pi.hole`. The client
                sets its path to `/api`, where the REST API is, so
                `http://pi.hole/api` works too, and any other path is
                replaced.
            auth: Logs in to the Pi-hole and sends its session on requests.
                Closing the client logs out.
            name: What to call the Pi-hole where several are told apart, such
                as in the combined statistics: its `name` attribute. By
                default, its host, such as `pi.hole`.
            verify: How to check the Pi-hole's HTTPS certificate: an
                `ssl.SSLContext` that trusts Pi-hole's self-signed one, or
                `False` to skip the check.
            transport: Sends the requests in place of the network, such as an
                `httpx2.MockTransport` in tests. `AsyncPiHole` takes an async
                one.
        """
        base_url = URL(base_url).copy_with(path="/api")
        # `super()` is `ClientX` or `AsyncClientX`, next in the subclass's MRO,
        # which pyright can't see from this class.
        cast("Any", super()).__init__(base_url, auth=auth, verify=verify, transport=transport)
        self.name = name or base_url.host


class PiHole(_BasePiHole[BaseTransport], ClientX, user_agent=f"gravitywell/{__version__}", error_model=ErrorResponse):
    """A client for a Pi-hole's v6 REST API.

    Closing the client logs out of its session.
    """

    # First, so the tools that answer in one call lead the AI tools.
    insights = Insights()
    domains = Domains()
    action = Action()
    clients = Clients()
    cluster = Cluster()
    config = Config()
    dhcp = Dhcp()
    dns = Dns()
    groups = Groups()
    history = History()
    info = Info()
    lists = Lists()
    logs = Logs()
    network = Network()
    padd = Padd()
    queries = Queries()
    search = Search()
    sessions = Sessions()
    stats = Stats()
    teleporter = Teleporter()

    def close(self) -> None:
        try:
            self._log_out()
        finally:
            super().close()

    def __exit__(
        self,
        exc_type: type[BaseException] | None = None,
        exc_value: BaseException | None = None,
        traceback: TracebackType | None = None,
    ) -> None:
        try:
            self._log_out()
        finally:
            super().__exit__(exc_type, exc_value, traceback)

    def _log_out(self) -> None:
        if isinstance(self.auth, PiHoleAuth):
            self.auth.log_out(self)


class AsyncPiHole(
    _BasePiHole[AsyncBaseTransport], AsyncClientX, user_agent=f"gravitywell/{__version__}", error_model=ErrorResponse
):
    """The async version of `PiHole`."""

    insights = AsyncInsights()
    domains = AsyncDomains()
    action = AsyncAction()
    clients = AsyncClients()
    cluster = AsyncCluster()
    config = AsyncConfig()
    dhcp = AsyncDhcp()
    dns = AsyncDns()
    groups = AsyncGroups()
    history = AsyncHistory()
    info = AsyncInfo()
    lists = AsyncLists()
    logs = AsyncLogs()
    network = AsyncNetwork()
    padd = AsyncPadd()
    queries = AsyncQueries()
    search = AsyncSearch()
    sessions = AsyncSessions()
    stats = AsyncStats()
    teleporter = AsyncTeleporter()

    async def aclose(self) -> None:
        try:
            await self._log_out()
        finally:
            await super().aclose()

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None = None,
        exc_value: BaseException | None = None,
        traceback: TracebackType | None = None,
    ) -> None:
        try:
            await self._log_out()
        finally:
            await super().__aexit__(exc_type, exc_value, traceback)

    async def _log_out(self) -> None:
        if isinstance(self.auth, PiHoleAuth):
            await self.auth.alog_out(self)
