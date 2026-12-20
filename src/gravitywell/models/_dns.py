"""Models for the DNS control endpoints, under `/dns`."""

from typing import Literal

from pydantic import BaseModel, Field

from gravitywell.models._base import BLOCKING_STATUS, BaseResponse, BlockingStatus


class BlockingResponse(BaseResponse):
    """Whether the Pi-hole is blocking ads and trackers, and for how long."""

    blocking: BlockingStatus = Field(description=BLOCKING_STATUS)
    timer: float | None = Field(
        description=(
            "Seconds until the status switches back on its own, such as `299.5`, or `null` if the status is permanent."
        )
    )


_ROLE = "The Pi-hole: `primary` or `secondary`."


class PiHoleBlocking(BaseModel):
    """One Pi-hole's blocking status after the change."""

    pihole: Literal["primary", "secondary"] = Field(description=_ROLE)
    blocking: BlockingStatus = Field(description=BLOCKING_STATUS)
    timer: float | None = Field(
        description="Seconds until the status switches back on its own, or `null` if the status is permanent."
    )


class BlockingFailure(BaseModel):
    """A Pi-hole whose blocking didn't change, as it didn't answer."""

    pihole: Literal["primary", "secondary"] = Field(description=_ROLE)
    error: str = Field(
        description="What went wrong, such as `It answered with an error (401).` or `It couldn't be reached "
        "(ConnectError).`"
    )


class BothBlocking(BaseModel):
    """Both Pi-holes' blocking after a change to each.

    A Pi-hole that didn't answer is in `failed`, and kept its status.
    """

    piholes: list[PiHoleBlocking] = Field(description="Each Pi-hole that changed, the primary first.")
    failed: list[BlockingFailure] = Field(description="Each Pi-hole that didn't.")
