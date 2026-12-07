"""A third-party, typed client for the Pi-hole v6 REST API.

The models of request and response bodies are in `gravitywell.models`.

Example:
    import os

    from gravitywell import PiHole, PiHoleAuth

    auth = PiHoleAuth(os.environ["PIHOLE_PASSWORD"])
    with PiHole("http://pi.hole", auth=auth) as api:
        print(api.info.version().version.ftl.local.version)
"""

from gravitywell._auth import PiHoleAuth
from gravitywell._client import AsyncPiHole, PiHole
from gravitywell._combine import acombine_stats, combine_stats
from gravitywell._replicate import areplicate, replicate
from gravitywell._version import PIHOLE_VERSIONS, __version__

__all__ = [
    # gravitywell._version
    "PIHOLE_VERSIONS",
    "__version__",
    # gravitywell._auth
    "PiHoleAuth",
    # gravitywell._client
    "AsyncPiHole",
    "PiHole",
    # gravitywell._combine
    "acombine_stats",
    "combine_stats",
    # gravitywell._replicate
    "areplicate",
    "replicate",
]
