"""Models for the DNS control endpoints, under `/dns`."""

from typing import Literal

from pydantic import BaseModel, Field

from gravitywell.models._base import BLOCKING_STATUS, BaseResponse, BlockingStatus


class BlockingOverride(BaseModel):
    """A client or group whose blocking differs from the Pi-hole's own.

    Either `client` or `group` is set, and the other is `null`.
    """

    client: str | None = Field(
        default=None,
        description="The client's IP address, such as `192.168.1.50`, or the client as configured on the Pi-hole, "
        "such as `192.168.1.48/29`.",
    )
    group: str | None = Field(default=None, description="The group's name, such as `Kids`.")
    name: str | None = Field(
        default=None, description="The client's hostname, such as `laptop`, or `null` if unknown or for a group."
    )
    blocking: bool = Field(description="`true` if ads and trackers are blocked for it, `false` if they get through.")
    timer: float | None = Field(
        description="Seconds until it follows the Pi-hole's own status again, such as `299.5`, or `null` if it has "
        "no timer."
    )


class DomainAllowance(BaseModel):
    """A blocked domain that one client can reach for a while."""

    client: str = Field(description="The client's IP address, such as `192.168.1.50`.")
    name: str | None = Field(description="The client's hostname, such as `laptop`, or `null` if unknown.")
    domain: str = Field(description="The domain, such as `example.com`.")
    timer: float = Field(description="Seconds until the domain is blocked again, such as `299.5`.")


class BlockingResponse(BaseResponse):
    """Whether the Pi-hole is blocking ads and trackers, and for how long."""

    blocking: BlockingStatus = Field(description=BLOCKING_STATUS)
    timer: float | None = Field(
        description=(
            "Seconds until the status switches back on its own, such as `299.5`, or `null` if the status is permanent."
        )
    )
    overrides: list[BlockingOverride] = Field(
        description="The clients and groups with a blocking status of their own, or an empty list."
    )
    allowances: list[DomainAllowance] = Field(
        description="The domains let through for one client for a while, or an empty list."
    )


_ROLE = "The Pi-hole: `primary` or `secondary`."


class PiHoleBlocking(BlockingResponse):
    """One Pi-hole's blocking status after the change."""

    pihole: Literal["primary", "secondary"] = Field(description=_ROLE)


class BlockingFailure(BaseModel):
    """A Pi-hole whose blocking didn't change, and why."""

    pihole: Literal["primary", "secondary"] = Field(description=_ROLE)
    error: str = Field(
        description="What went wrong, such as `It answered with an error (401).`, `It couldn't be reached "
        "(ConnectError).` or `It doesn't know that client.`"
    )


class BothBlocking(BaseModel):
    """Both Pi-holes' blocking after a change to each.

    A Pi-hole that didn't change is in `failed`, and kept its status.
    """

    piholes: list[PiHoleBlocking] = Field(description="Each Pi-hole that changed, the primary first.")
    failed: list[BlockingFailure] = Field(description="Each Pi-hole that didn't.")
