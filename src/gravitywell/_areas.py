"""The API areas of gravitywell's AI tools: the names `--areas` takes."""

from clientx.tools import Tool, list_tools

from gravitywell._auth import PiHoleAuth
from gravitywell._client import PiHole

# The area, and tag, of `replicate_to_secondary`, which isn't a client's tool.
REPLICATE = "replicate"


def areas_of(tools: list[Tool]) -> list[str]:
    """Return the areas of a client's tools, and `replicate`, sorted."""
    return sorted({tool.tags[0] for tool in tools} | {REPLICATE})


def known_areas() -> list[str]:
    """Return every area, sorted, without a Pi-hole to connect to."""
    # ClientX lists a client's tools, not a class's: this one never connects.
    with PiHole("http://pi.hole", auth=PiHoleAuth("")) as api:
        return areas_of(list_tools(api))
