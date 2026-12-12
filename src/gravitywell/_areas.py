"""The API areas of gravitywell's AI tools: the names `--areas` takes."""

from clientx.tools import Tool, list_tools

from gravitywell._auth import PiHoleAuth
from gravitywell._client import AsyncPiHole
from gravitywell._pair import PiHolePair


def areas_of(tools: list[Tool]) -> list[str]:
    """Return the areas of `tools`, each one's first tag, sorted."""
    return sorted({tool.tags[0] for tool in tools})


def all_tools(api: AsyncPiHole) -> list[Tool]:
    """Return `api`'s tools and those it would have with a secondary."""
    # Listing a tool set's tools calls neither client, so `api` stands in for
    # the secondary.
    return list_tools(api) + list_tools(PiHolePair(api, api))


def known_areas() -> list[str]:
    """Return every area, sorted, without a Pi-hole to connect to."""
    # ClientX lists a client's tools, not a class's. Creating an async client
    # opens nothing, so there's nothing to close.
    return areas_of(all_tools(AsyncPiHole("http://pi.hole", auth=PiHoleAuth(""))))
