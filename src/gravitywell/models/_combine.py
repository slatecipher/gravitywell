"""The models of `combine_stats`: several Pi-holes' statistics as one."""

from pydantic import BaseModel, Field

from gravitywell.models._dns import BlockingResponse
from gravitywell.models._history import ActivitySlot
from gravitywell.models._insights import ComponentUpdate
from gravitywell.models._stats import SummaryResponse

_NAME = "What the Pi-hole is called, such as `upstairs`: by default, its host."
_HOST = "Its host, from the client's URL, such as `192.168.1.2` or `pi.hole`."


class CombinedQueries(BaseModel):
    """The Pi-holes' queries in the last 24 hours, added up."""

    total: int = Field(description="Queries received.")
    blocked: int = Field(description="Queries blocked.")
    percent_blocked: float = Field(
        description="Share of queries blocked, in percent from 0 to 100, such as `34.5`: `blocked` of `total`, not an "
        "average of each Pi-hole's share."
    )
    forwarded: int = Field(description="Queries answered by an upstream DNS server.")
    cached: int = Field(description="Queries answered from the cache or a Pi-hole's own configuration.")
    frequency: float = Field(description="Queries per second, averaged over the last 30 seconds.")


class PiHoleStats(BaseModel):
    """One Pi-hole's statistics, of those combined."""

    name: str = Field(description=_NAME)
    host: str = Field(description=_HOST)
    summary: SummaryResponse
    blocking: BlockingResponse
    messages: int = Field(description="Problems the Pi-hole reports: its diagnosis messages.")
    updates: list[ComponentUpdate] = Field(description="Its components with a newer release available.")
    ftl_uptime_ms: float = Field(
        description="Milliseconds since its FTL started. For a while after a start, FTL is still reading the last 24 "
        "hours back from its database, so its counts are low."
    )


class PiHoleFailure(BaseModel):
    """A Pi-hole that didn't answer, and so isn't in the combined statistics."""

    name: str = Field(description=_NAME)
    host: str = Field(description=_HOST)
    error: str = Field(
        description="What went wrong, such as `It answered with an error (401).` or `It couldn't be reached "
        "(ConnectError).`"
    )


class CombinedStats(BaseModel):
    """Several Pi-holes' activity in the last 24 hours, as one network's.

    Only the Pi-holes that answered count: those in `piholes`.
    """

    queries: CombinedQueries
    active_clients: int | None = Field(
        description="Devices that sent a query in the last 24 hours, to any of the Pi-holes, each counted once by IP "
        "address, though it used several; a Pi-hole's own `127.0.0.1` and `::1` count once for each Pi-hole. `null` "
        "if a Pi-hole's privacy level hides its clients."
    )
    history: list[ActivitySlot] = Field(
        description="The queries in each 10-minute slot of the last 24 hours, added up across the Pi-holes, oldest "
        "first."
    )
    blocking: bool = Field(description="Whether every Pi-hole that answered is blocking: its status is `enabled`.")
    piholes: list[PiHoleStats] = Field(description="Each Pi-hole that answered, in the order given.")
    failed: list[PiHoleFailure] = Field(description="Each Pi-hole that didn't, in the order given.")
