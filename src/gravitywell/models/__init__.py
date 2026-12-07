"""The Pydantic models of the Pi-hole's request and response bodies.

Example:
    import os

    from gravitywell import PiHole, PiHoleAuth
    from gravitywell.models import VersionResponse

    auth = PiHoleAuth(os.environ["PIHOLE_PASSWORD"])
    with PiHole("http://pi.hole", auth=auth) as api:
        body: VersionResponse = api.info.version()
"""

from gravitywell.models._action import GravityUpdate
from gravitywell.models._auth import (
    ActiveSession,
    ActiveSessionsResponse,
    Session,
    SessionResponse,
    SessionTls,
)
from gravitywell.models._base import BaseResponse, ProcessedItem, ProcessedItems, ProcessingError
from gravitywell.models._clients import (
    ChangedClientsResponse,
    ClientKey,
    ClientsResponse,
    ClientSuggestion,
    ClientSuggestionsResponse,
    ConfiguredClient,
)
from gravitywell.models._combine import CombinedQueries, CombinedStats, PiHoleFailure, PiHoleStats
from gravitywell.models._config import (
    AllowedValue,
    ChangedSettingsResponse,
    CnameRecord,
    CnameRecordsResponse,
    ConfigSetting,
    ConfigSettingsResponse,
    DnsRecord,
    DnsRecordsResponse,
    ReverseServer,
    ReverseServersResponse,
    StaticLease,
    StaticLeasesResponse,
    UpstreamServersResponse,
)
from gravitywell.models._dhcp import DhcpLease, DhcpLeasesResponse
from gravitywell.models._dns import BlockingResponse
from gravitywell.models._domains import (
    ChangedDomainsResponse,
    DomainRule,
    DomainRuleKey,
    DomainsResponse,
    RuleKind,
    RuleType,
)
from gravitywell.models._groups import ChangedGroupsResponse, Group, GroupKey, GroupsResponse
from gravitywell.models._history import (
    ActivityResponse,
    ActivitySlot,
    ClientActivityResponse,
    ClientActivitySlot,
    DatabaseActivityResponse,
    DatabaseActivitySlot,
    DatabaseClientActivityResponse,
    DatabaseClientActivitySlot,
    HistoryClient,
)
from gravitywell.models._info import (
    AllowDenyCounts,
    CacheContent,
    CacheCount,
    ClientCounts,
    ComponentVersion,
    CpuLoad,
    CpuUsage,
    DatabaseInfoResponse,
    DhcpLeases,
    DhcpMetrics,
    DiagnosisMessage,
    DnsCache,
    DnsMetrics,
    DnsReplies,
    EnabledCount,
    FtlInfo,
    FtlInfoResponse,
    FtlUsage,
    GravityCounts,
    HostInfo,
    HostInfoResponse,
    LocalVersion,
    MemoryUsage,
    MessageCountResponse,
    MessagesResponse,
    Metrics,
    MetricsResponse,
    RamUsage,
    RemoteVersion,
    Sensor,
    Sensors,
    SensorsResponse,
    SwapUsage,
    SystemInfo,
    SystemInfoResponse,
    Temperature,
    Uname,
    VersionResponse,
    Versions,
)
from gravitywell.models._insights import ClientExplanation, ComponentUpdate, DomainExplanation, HealthReport
from gravitywell.models._lists import ChangedListsResponse, ListKey, ListsResponse, ListType, SubscribedList
from gravitywell.models._logs import LogLine, LogResponse
from gravitywell.models._network import (
    DeviceAddress,
    Gateway,
    GatewayResponse,
    InterfaceAddress,
    InterfacesResponse,
    InterfaceStats,
    InterfaceTraffic,
    NetworkDevice,
    NetworkDevicesResponse,
    NetworkInterface,
    Route,
    RoutesResponse,
)
from gravitywell.models._padd import (
    PaddCache,
    PaddConfig,
    PaddInterface,
    PaddInterfaces,
    PaddQueries,
    PaddResponse,
    PaddSensors,
)
from gravitywell.models._queries import (
    DnssecStatus,
    ExtendedDnsError,
    LoggedQuery,
    QueryClient,
    QueryLogResponse,
    QueryReply,
    QueryStatus,
    QuerySuggestions,
    QuerySuggestionsResponse,
    ReplyType,
)
from gravitywell.models._replication import ReplicationReport
from gravitywell.models._search import (
    ListMatch,
    ListMatchCounts,
    RuleMatchCounts,
    SearchCounts,
    SearchResponse,
    SearchResults,
)
from gravitywell.models._stats import (
    ClientSummary,
    DatabaseSummaryResponse,
    DatabaseTopClient,
    DatabaseTopClientsResponse,
    DatabaseTopDomainsResponse,
    DatabaseUpstream,
    DatabaseUpstreamsResponse,
    GravitySummary,
    QuerySummary,
    QueryTypesResponse,
    RecentBlockedResponse,
    SummaryResponse,
    TopClient,
    TopClientsResponse,
    TopDomain,
    TopDomainsResponse,
    Upstream,
    UpstreamsResponse,
    UpstreamStatistics,
)
from gravitywell.models._teleporter import (
    GravityTables,
    RestoreParts,
    RestoreResponse,
)
from gravitywell.models._time import TimeRange

__all__ = [
    # gravitywell.models._action
    "GravityUpdate",
    # gravitywell.models._auth
    "ActiveSession",
    "ActiveSessionsResponse",
    "Session",
    "SessionResponse",
    "SessionTls",
    # gravitywell.models._base
    "BaseResponse",
    "ProcessedItem",
    "ProcessedItems",
    "ProcessingError",
    # gravitywell.models._dns
    "BlockingResponse",
    # gravitywell.models._clients
    "ChangedClientsResponse",
    "ClientKey",
    "ClientSuggestion",
    "ClientSuggestionsResponse",
    "ClientsResponse",
    "ConfiguredClient",
    # gravitywell.models._combine
    "CombinedQueries",
    "CombinedStats",
    "PiHoleFailure",
    "PiHoleStats",
    # gravitywell.models._config
    "AllowedValue",
    "ChangedSettingsResponse",
    "CnameRecord",
    "CnameRecordsResponse",
    "ConfigSetting",
    "ConfigSettingsResponse",
    "DnsRecord",
    "DnsRecordsResponse",
    "ReverseServer",
    "ReverseServersResponse",
    "StaticLease",
    "StaticLeasesResponse",
    "UpstreamServersResponse",
    # gravitywell.models._dhcp
    "DhcpLease",
    "DhcpLeasesResponse",
    # gravitywell.models._domains
    "ChangedDomainsResponse",
    "DomainRule",
    "DomainRuleKey",
    "DomainsResponse",
    "RuleKind",
    "RuleType",
    # gravitywell.models._groups
    "ChangedGroupsResponse",
    "Group",
    "GroupKey",
    "GroupsResponse",
    # gravitywell.models._history
    "ActivityResponse",
    "ActivitySlot",
    "ClientActivityResponse",
    "ClientActivitySlot",
    "DatabaseActivityResponse",
    "DatabaseActivitySlot",
    "DatabaseClientActivityResponse",
    "DatabaseClientActivitySlot",
    "HistoryClient",
    # gravitywell.models._info
    "AllowDenyCounts",
    "CacheContent",
    "CacheCount",
    "ClientCounts",
    "ComponentVersion",
    "CpuLoad",
    "CpuUsage",
    "DatabaseInfoResponse",
    "DhcpLeases",
    "DhcpMetrics",
    "DiagnosisMessage",
    "DnsCache",
    "DnsMetrics",
    "DnsReplies",
    "EnabledCount",
    "FtlInfo",
    "FtlInfoResponse",
    "FtlUsage",
    "GravityCounts",
    "HostInfo",
    "HostInfoResponse",
    "LocalVersion",
    "MemoryUsage",
    "MessageCountResponse",
    "MessagesResponse",
    "Metrics",
    "MetricsResponse",
    "RamUsage",
    "RemoteVersion",
    "Sensor",
    "Sensors",
    "SensorsResponse",
    "SwapUsage",
    "SystemInfo",
    "SystemInfoResponse",
    "Temperature",
    "Uname",
    "VersionResponse",
    "Versions",
    # gravitywell.models._insights
    "ClientExplanation",
    "ComponentUpdate",
    "DomainExplanation",
    "HealthReport",
    # gravitywell.models._lists
    "ChangedListsResponse",
    "ListKey",
    "ListsResponse",
    "ListType",
    "SubscribedList",
    # gravitywell.models._logs
    "LogLine",
    "LogResponse",
    # gravitywell.models._network
    "DeviceAddress",
    "Gateway",
    "GatewayResponse",
    "InterfaceAddress",
    "InterfaceStats",
    "InterfaceTraffic",
    "InterfacesResponse",
    "NetworkDevice",
    "NetworkDevicesResponse",
    "NetworkInterface",
    "Route",
    "RoutesResponse",
    # gravitywell.models._padd
    "PaddCache",
    "PaddConfig",
    "PaddInterface",
    "PaddInterfaces",
    "PaddQueries",
    "PaddResponse",
    "PaddSensors",
    # gravitywell.models._queries
    "DnssecStatus",
    "ExtendedDnsError",
    "LoggedQuery",
    "QueryClient",
    "QueryLogResponse",
    "QueryReply",
    "QueryStatus",
    "QuerySuggestions",
    "QuerySuggestionsResponse",
    "ReplyType",
    # gravitywell.models._search
    "ListMatch",
    "ListMatchCounts",
    "RuleMatchCounts",
    "SearchCounts",
    "SearchResponse",
    "SearchResults",
    # gravitywell.models._stats
    "ClientSummary",
    "DatabaseSummaryResponse",
    "DatabaseTopClient",
    "DatabaseTopClientsResponse",
    "DatabaseTopDomainsResponse",
    "DatabaseUpstream",
    "DatabaseUpstreamsResponse",
    "GravitySummary",
    "QuerySummary",
    "QueryTypesResponse",
    "RecentBlockedResponse",
    "SummaryResponse",
    "TopClient",
    "TopClientsResponse",
    "TopDomain",
    "TopDomainsResponse",
    "Upstream",
    "UpstreamStatistics",
    "UpstreamsResponse",
    # gravitywell.models._replication
    "ReplicationReport",
    # gravitywell.models._teleporter
    "GravityTables",
    "RestoreParts",
    "RestoreResponse",
    # gravitywell.models._time
    "TimeRange",
]
