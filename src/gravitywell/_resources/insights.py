"""The insights tools, which answer in one call what takes several endpoints.

`Insights` and `AsyncInsights` declare the client's resources they use, make
the requests through them, and pass the replies to the functions here, which
build the answer, so the sync and async tools share it:

    with PiHole("http://pi.hole", auth=PiHoleAuth(password)) as api:
        report = api.insights.check_health()
"""

import ipaddress
from collections.abc import Iterable
from typing import Annotated, Literal

from clientx import ArgumentError, AsyncResource, Resource
from clientx.tools import tool
from pydantic import Field

from gravitywell._resources.clients import AsyncClients, Clients
from gravitywell._resources.dns import AsyncDns, Dns
from gravitywell._resources.groups import AsyncGroups, Groups
from gravitywell._resources.info import AsyncInfo, Info
from gravitywell._resources.lists import AsyncLists, Lists
from gravitywell._resources.network import AsyncNetwork, Network
from gravitywell._resources.padd import AsyncPadd, Padd
from gravitywell._resources.queries import AsyncQueries, Queries
from gravitywell._resources.search import AsyncSearch, Search
from gravitywell.models import (
    BlockingOverride,
    BlockingResponse,
    ClientExplanation,
    ClientsResponse,
    ComponentUpdate,
    ComponentVersion,
    ConfiguredClient,
    DomainExplanation,
    GroupsResponse,
    HealthReport,
    ListsResponse,
    MessagesResponse,
    NetworkDevice,
    NetworkDevicesResponse,
    PaddResponse,
    QueryLogResponse,
    SearchResponse,
    SubscribedList,
    VersionResponse,
)

# Enough to find any device on a home or office network, and all its addresses.
_MAX_DEVICES = 1000
_MAX_ADDRESSES = 100
# The thresholds `check_health` reports from, in percent.
_RAM_LIMIT = 90.0
_LOAD_LIMIT = 100.0
_COMPONENT_NAMES = {"core": "Pi-hole's core", "web": "the web interface", "ftl": "FTL"}


def _ip(value: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    try:
        return ipaddress.ip_address(value)
    except ValueError:
        return None


def _check_address(address: str) -> None:
    """Raise `ArgumentError` if the address isn't an IP address."""
    if _ip(address) is None:
        raise ArgumentError(f"`{address}` isn't an IP address, such as `192.168.1.235`.", parameter="address")


def _group_names(groups: GroupsResponse, ids: Iterable[int]) -> dict[int, str]:
    wanted = set(ids)
    return {group.id: group.name for group in groups.groups if group.id in wanted}


def _explain_domain(
    domain: str, blocking: BlockingResponse, search: SearchResponse, groups: GroupsResponse, queries: QueryLogResponse
) -> DomainExplanation:
    rules, lists = search.search.domains, search.search.gravity
    return DomainExplanation(
        domain=domain,
        blocking=blocking.blocking,
        blocking_timer=blocking.timer,
        overrides=blocking.overrides,
        # Pi-hole stores a domain in lower case, without the trailing dot.
        allowances=[each for each in blocking.allowances if each.domain == domain.lower().removesuffix(".")],
        rules=rules,
        lists=lists,
        groups=_group_names(groups, (group for item in [*rules, *lists] for group in item.groups)),
        recent_queries=queries.queries,
    )


def _match_rank(record: ConfiguredClient, address: str, device: NetworkDevice | None) -> tuple[int, int] | None:
    """Rank how a client record matches, in the order Pi-hole tries them.

    FTL looks for the client's IP address, or a subnet holding it, then its MAC
    address, its hostname and its interface, and the first kind that matches
    sets its groups. Of several subnets, it takes the narrowest, hence the
    second number. `None` if the record doesn't match.
    """
    value = record.client
    if _ip(value) == _ip(address):
        return 0, 0
    if "/" in value:
        try:
            network = ipaddress.ip_network(value, strict=False)
            if ipaddress.ip_address(address) in network:
                return 1, -network.prefixlen
        except ValueError:
            return None
    if device is None:
        return None
    if value.lower() == device.hwaddr.lower():
        return 2, 0
    if value.lower() in {ip.name.lower() for ip in device.ips if ip.name}:
        return 3, 0
    if value == f":{device.interface}":
        return 4, 0
    return None


def _client_overrides(
    address: str, matches: list[ConfiguredClient], groups: GroupsResponse, overrides: list[BlockingOverride]
) -> list[BlockingOverride]:
    """Return the overrides that apply to a client, the one in effect first.

    FTL takes the address's own, then that of the client record it matched,
    then its groups', where one that turns blocking on wins.
    """
    record = matches[0] if matches else None
    group_ids = record.groups if record else [0]
    names = {group.name for group in groups.groups if group.id in group_ids}
    own = [each for each in overrides if each.client and _ip(each.client) == _ip(address)]
    configured = [each for each in overrides if record and each.client == record.client and each not in own]
    grouped = [each for each in overrides if each.group in names]
    return [*own, *configured, *sorted(grouped, key=lambda each: not each.blocking)]


def _explain_client(
    address: str,
    blocking: BlockingResponse,
    devices: NetworkDevicesResponse,
    clients: ClientsResponse,
    groups: GroupsResponse,
    queries: QueryLogResponse,
) -> ClientExplanation:
    target = _ip(address)
    device = next((each for each in devices.devices if any(_ip(ip.ip) == target for ip in each.ips)), None)
    ranked = [
        (rank, record) for record in clients.clients if (rank := _match_rank(record, address, device)) is not None
    ]
    matches = [record for _, record in sorted(ranked, key=lambda pair: pair[0])]
    return ClientExplanation(
        address=address,
        device=device,
        blocking=blocking.blocking,
        blocking_timer=blocking.timer,
        overrides=_client_overrides(address, matches, groups, blocking.overrides),
        allowances=[each for each in blocking.allowances if _ip(each.client) == target],
        clients=matches,
        groups=_group_names(groups, (group for record in matches for group in record.groups)),
        recent_queries=queries.queries,
    )


def _lists(count: int) -> str:
    return "1 enabled list" if count == 1 else f"{count} enabled lists"


def _blocking_findings(blocking: BlockingResponse, gravity_size: int) -> list[str]:
    findings: list[str] = []
    if blocking.blocking in ("failure", "failed"):
        findings.append("The DNS server isn't running, so the Pi-hole answers no queries.")
    elif blocking.blocking == "disabled":
        until = f": it resumes in {blocking.timer:.0f} seconds" if blocking.timer else ""
        # Without a timer, Pi-hole ignores the overrides.
        kept = sum(each.blocking for each in blocking.overrides) if blocking.timer else 0
        but = f", except for {kept} client{'' if kept == 1 else 's'} or group{'' if kept == 1 else 's'}" if kept else ""
        findings.append(f"Blocking is disabled, so every domain gets through{but}{until}.")
    elif blocking.blocking == "unknown":
        findings.append("The blocking status isn't known yet, as while the Pi-hole starts.")
    if gravity_size == 0:
        findings.append("The blocklists hold no domains: add a list, or run a gravity update.")
    return findings


def _list_findings(problem_lists: list[SubscribedList]) -> tuple[list[str], list[str]]:
    """Find the lists in effect no more, and those that can wait."""
    missing = sum(each.status == 4 for each in problem_lists)
    stale = sum(each.status == 3 for each in problem_lists)
    new = sum(each.status == 0 for each in problem_lists)
    urgent: list[str] = []
    later: list[str] = []
    if missing:
        urgent.append(f"{_lists(missing)} couldn't be downloaded and have no copy, so their domains aren't in effect.")
    if stale:
        later.append(f"{_lists(stale)} couldn't be downloaded in the last gravity update, so an older copy is in use.")
    if new:
        later.append(f"{_lists(new)} {'hasn' if new == 1 else 'haven'}'t been downloaded yet: run a gravity update.")
    return urgent, later


def _system_findings(padd: PaddResponse) -> list[str]:
    findings: list[str] = []
    sensors, system = padd.sensors, padd.system
    if sensors.cpu_temp is not None and sensors.cpu_temp >= sensors.hot_limit:
        findings.append(
            f"The CPU is at {sensors.cpu_temp:.0f}°{sensors.unit}, at or above the "
            f"{sensors.hot_limit:.0f}°{sensors.unit} limit."
        )
    if system.memory.ram.percent_used >= _RAM_LIMIT:
        findings.append(f"RAM is {system.memory.ram.percent_used:.0f}% used.")
    if len(system.cpu.load.percent) > 1 and system.cpu.load.percent[1] >= _LOAD_LIMIT:
        findings.append(f"The 5-minute load is {system.cpu.load.percent[1]:.0f}% of the CPU's cores.")
    return findings


def component_updates(versions: VersionResponse) -> list[ComponentUpdate]:
    components: tuple[tuple[Literal["core", "web", "ftl"], ComponentVersion], ...] = (
        ("core", versions.version.core),
        ("web", versions.version.web),
        ("ftl", versions.version.ftl),
    )
    return [
        ComponentUpdate(component=component, installed=installed, available=available)
        for component, version in components
        if version.remote
        and (installed := version.local.version)
        and (available := version.remote.version)
        and installed != available
    ]


def _check_health(
    blocking: BlockingResponse,
    messages: MessagesResponse,
    versions: VersionResponse,
    lists: ListsResponse,
    padd: PaddResponse,
) -> HealthReport:
    problem_lists = [each for each in lists.lists if each.enabled and each.status in (0, 3, 4)]
    urgent_lists, later_lists = _list_findings(problem_lists)
    count = len(messages.messages)
    reported = [f"The Pi-hole reported {count} problem{'' if count == 1 else 's'}, in `messages`."] if count else []
    updates = component_updates(versions)
    findings = [
        *_blocking_findings(blocking, padd.gravity_size),
        *urgent_lists,
        *reported,
        *_system_findings(padd),
        *later_lists,
        *(
            f"An update is available for {_COMPONENT_NAMES[update.component]}: {update.installed} to "
            f"{update.available}."
            for update in updates
        ),
    ]
    return HealthReport(
        findings=findings,
        blocking=blocking.blocking,
        blocking_timer=blocking.timer,
        messages=messages.messages,
        updates=updates,
        problem_lists=problem_lists,
        gravity_size=padd.gravity_size,
        system=padd.system,
        sensors=padd.sensors,
    )


# How many of a domain's or client's newest queries the explain tools include.
_Recent = Annotated[int, Field(ge=1, le=100)]


class Insights(Resource, tags=["insights"]):
    """Answers that take several endpoints, such as why a domain is blocked."""

    # The client's resources these tools use, mounted under the same names.
    clients: Clients
    dns: Dns
    groups: Groups
    info: Info
    lists: Lists
    network: Network
    padd: Padd
    queries: Queries
    search: Search

    @tool(read_only=True, idempotent=True)
    def explain_domain(self, domain: str, recent: _Recent = 10) -> DomainExplanation:
        """Explain what the Pi-hole does with a domain, and why, in one call.

        It gathers the blocking status, the allow and deny rules and the lists
        that match the domain, the names of their groups, and its newest
        queries, whose status says what the Pi-hole did. Use it to answer why a
        domain is blocked or allowed, rather than calling the search, groups and
        query log endpoints in turn. For each client, Pi-hole decides in this
        order, using only the rules and lists of the client's groups: an allow
        rule, exact or regex, lets the domain through; else an exact deny rule
        blocks it; else an allowlist lets it through; else a blocklist blocks
        it; else a regex deny rule blocks it. Before any of these, `overrides`
        and `allowances` name the clients and groups it treats differently for
        now. It changes nothing.

        Args:
            domain: The domain, such as `ads.example.com`.
            recent: How many of its newest queries to include, 1 to 100.
        """
        return _explain_domain(
            domain,
            self.dns.blocking(),
            self.search.lists(domain),
            self.groups.list(),
            self.queries.log(domain=domain, count=recent),
        )

    @tool(read_only=True, idempotent=True)
    def explain_client(self, address: str, recent: _Recent = 10) -> ClientExplanation:
        """Explain who a client is, which groups it's in, and what it asked for.

        It gathers the device with the IP address from the Pi-hole's network
        table (its MAC address, maker, hostnames and activity), the client
        records that match it, the names of their groups, its newest queries,
        and whether blocking is on for it. Use it to identify a device seen in
        the query log or the top clients, or to see why nothing is blocked for
        one. A device's groups come from the first kind of client record
        that matches it, in this order: IP address or subnet, MAC address,
        hostname, interface; with none, it's in the Default group only. An
        address that isn't an IP address is refused. It changes nothing.

        Args:
            address: The client's IP address, such as `192.168.1.235`.
            recent: How many of its newest queries to include, 1 to 100.
        """
        _check_address(address)
        return _explain_client(
            address,
            self.dns.blocking(),
            self.network.devices(max_devices=_MAX_DEVICES, max_addresses=_MAX_ADDRESSES),
            self.clients.list(),
            self.groups.list(),
            self.queries.log(client_ip=address, count=recent),
        )

    @tool(read_only=True, idempotent=True)
    def check_health(self) -> HealthReport:
        """Check the Pi-hole's health in one call, and list what's wrong.

        Its `findings` name the problems in plain words, the most urgent first,
        and are empty when all is well: DNS not running, blocking off, empty or
        failed blocklists, problems the Pi-hole reported, an overheating CPU,
        high memory use or load, lists not downloaded yet, and updates
        available. The other fields hold the details. Use it to answer whether
        the Pi-hole is all right; the PADD summary shows activity rather than
        problems. It changes nothing.
        """
        return _check_health(
            self.dns.blocking(),
            self.info.messages(),
            self.info.version(),
            self.lists.list(),
            self.padd.summary(),
        )


class AsyncInsights(AsyncResource, tags=["insights"]):
    """Answers that take several endpoints, such as why a domain is blocked."""

    # The client's resources these tools use, mounted under the same names.
    clients: AsyncClients
    dns: AsyncDns
    groups: AsyncGroups
    info: AsyncInfo
    lists: AsyncLists
    network: AsyncNetwork
    padd: AsyncPadd
    queries: AsyncQueries
    search: AsyncSearch

    @tool(read_only=True, idempotent=True)
    async def explain_domain(self, domain: str, recent: _Recent = 10) -> DomainExplanation:
        """Explain what the Pi-hole does with a domain, and why, in one call.

        It gathers the blocking status, the allow and deny rules and the lists
        that match the domain, the names of their groups, and its newest
        queries, whose status says what the Pi-hole did. Use it to answer why a
        domain is blocked or allowed, rather than calling the search, groups and
        query log endpoints in turn. For each client, Pi-hole decides in this
        order, using only the rules and lists of the client's groups: an allow
        rule, exact or regex, lets the domain through; else an exact deny rule
        blocks it; else an allowlist lets it through; else a blocklist blocks
        it; else a regex deny rule blocks it. Before any of these, `overrides`
        and `allowances` name the clients and groups it treats differently for
        now. It changes nothing.

        Args:
            domain: The domain, such as `ads.example.com`.
            recent: How many of its newest queries to include, 1 to 100.
        """
        return _explain_domain(
            domain,
            await self.dns.blocking(),
            await self.search.lists(domain),
            await self.groups.list(),
            await self.queries.log(domain=domain, count=recent),
        )

    @tool(read_only=True, idempotent=True)
    async def explain_client(self, address: str, recent: _Recent = 10) -> ClientExplanation:
        """Explain who a client is, which groups it's in, and what it asked for.

        It gathers the device with the IP address from the Pi-hole's network
        table (its MAC address, maker, hostnames and activity), the client
        records that match it, the names of their groups, its newest queries,
        and whether blocking is on for it. Use it to identify a device seen in
        the query log or the top clients, or to see why nothing is blocked for
        one. A device's groups come from the first kind of client record
        that matches it, in this order: IP address or subnet, MAC address,
        hostname, interface; with none, it's in the Default group only. An
        address that isn't an IP address is refused. It changes nothing.

        Args:
            address: The client's IP address, such as `192.168.1.235`.
            recent: How many of its newest queries to include, 1 to 100.
        """
        _check_address(address)
        return _explain_client(
            address,
            await self.dns.blocking(),
            await self.network.devices(max_devices=_MAX_DEVICES, max_addresses=_MAX_ADDRESSES),
            await self.clients.list(),
            await self.groups.list(),
            await self.queries.log(client_ip=address, count=recent),
        )

    @tool(read_only=True, idempotent=True)
    async def check_health(self) -> HealthReport:
        """Check the Pi-hole's health in one call, and list what's wrong.

        Its `findings` name the problems in plain words, the most urgent first,
        and are empty when all is well: DNS not running, blocking off, empty or
        failed blocklists, problems the Pi-hole reported, an overheating CPU,
        high memory use or load, lists not downloaded yet, and updates
        available. The other fields hold the details. Use it to answer whether
        the Pi-hole is all right; the PADD summary shows activity rather than
        problems. It changes nothing.
        """
        return _check_health(
            await self.dns.blocking(),
            await self.info.messages(),
            await self.info.version(),
            await self.lists.list(),
            await self.padd.summary(),
        )
