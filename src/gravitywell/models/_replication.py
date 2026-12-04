"""The model of what `replicate` copied from one Pi-hole to another."""

from pydantic import BaseModel, Field

from gravitywell.models._action import GravityUpdate


class ReplicationReport(BaseModel):
    """What a replication copied to the secondary, and what it left alone."""

    tables: list[str] = Field(
        description="The gravity tables restored from the primary's backup, such as `etc/pihole/gravity.db->group`."
    )
    changed: list[str] = Field(
        description="The settings changed to the primary's values, by dotted key, such as `dns.upstreams`."
    )
    skipped: list[str] = Field(
        description="The settings that differ but were left as they were: set by an environment variable on the "
        "secondary, or unknown to it."
    )
    gravity: GravityUpdate | None = Field(
        description="The secondary's gravity update afterwards, or `null` if it wasn't asked for."
    )
