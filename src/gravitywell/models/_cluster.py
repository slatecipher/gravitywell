"""Models for the cluster endpoints, under `/cluster`."""

from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, Field

from gravitywell.models._base import BaseResponse


def _empty_as_none(value: object) -> object:
    """Read the empty text Pi-hole sends for what it doesn't know as `None`."""
    return None if value == "" else value


_Text = Annotated[str | None, BeforeValidator(_empty_as_none)]


class ClusterNode(BaseModel):
    """The Pi-hole that answered, as the others in its cluster see it."""

    name: str = Field(description="Its name, such as `pi-hole-1`.")
    version: str = Field(description="Its FTL version, such as `v7.0`.")
    pin: str | None = Field(
        default=None,
        description="The pin of its HTTPS certificate, which another Pi-hole needs to join through it. `null` until "
        "clustering runs.",
    )
    resolving: bool = Field(description="Whether it answers DNS.")
    quorum: bool = Field(
        description="Whether it sees enough of the cluster to take over DHCP or the cluster's shared IP address."
    )


class ClusterPeer(BaseModel):
    """A member of the cluster, as the Pi-hole that answered last saw it."""

    url: str = Field(description="Its URL in the cluster's member list, such as `https://192.168.1.3`.")
    is_self: bool = Field(alias="self", description="Whether it's the Pi-hole that answered.")
    name: _Text = Field(description="Its name, such as `pi-hole-2`, or `null` if it hasn't answered yet.")
    version: _Text = Field(description="Its FTL version, such as `v7.0`, or `null` if it hasn't answered yet.")
    reachable: bool = Field(description="Whether it answered the last check.")
    resolving: bool = Field(description="Whether it answers DNS.")
    last_seen: datetime | None = Field(description="When it last answered, in UTC, or `null` if it never has.")
    error: str | None = Field(description="Why it couldn't be reached, or `null` if it could.")


class ClusterState(BaseModel):
    """A cluster, as one of its Pi-holes sees it."""

    enabled: bool = Field(description="Whether clustering is turned on here.")
    running: bool = Field(
        description="Whether it's working. `false` while `enabled` is `true` means it couldn't start, or FTL is still "
        "restarting."
    )
    leader: _Text = Field(
        description="The name of the Pi-hole elected to lead DNS, or `null`. Settings can be changed on any of them."
    )
    dhcp_owner: _Text = Field(description="The name of the Pi-hole that serves DHCP, or `null` if none does.")
    last_round: datetime | None = Field(
        description="When it last checked the others, in UTC, or `null` if it hasn't yet."
    )
    node: ClusterNode = Field(description="The Pi-hole that answered.")
    peers: list[ClusterPeer] = Field(
        description="Every member of the cluster, the Pi-hole that answered included. Empty outside a cluster."
    )


class ClusterStatusResponse(BaseResponse):
    """The state of the Pi-hole's cluster."""

    cluster: ClusterState


class DiscoveredNode(BaseModel):
    """A clustered Pi-hole that answered on the network."""

    address: str = Field(description="Its IP address, such as `192.168.1.2`.")
    port: int = Field(description="The port it serves HTTPS on, or `0` if it doesn't.")
    url: str | None = Field(
        description="The URL to join its cluster through, such as `https://192.168.1.2:443`, or `null` if it doesn't "
        "serve HTTPS, which joining needs."
    )


class DiscoveredNodesResponse(BaseResponse):
    """The clustered Pi-holes found on the network."""

    nodes: list[DiscoveredNode] = Field(description="The Pi-holes that answered. Empty if none did.")


class LeaveClusterResponse(BaseResponse):
    """What leaving the cluster sets off."""

    restarting: bool = Field(description="Whether FTL restarts.")
    peers_told: bool | None = Field(
        default=None,
        description="`false` if clustering never started here, so the others still list this Pi-hole: remove it from "
        "`cluster.members` on one of them. `null` if it's telling them now.",
    )
