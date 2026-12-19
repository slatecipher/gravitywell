# Async clients

For async code, such as a web service or a bot, use `AsyncPiHole`. It has the same areas and methods as `PiHole`, as `async def` methods, and takes the same arguments:

<!-- docs_src/readme/quickstart_async.py -->
```python
import asyncio
import os

from gravitywell import AsyncPiHole, PiHoleAuth


async def main() -> None:
    auth = PiHoleAuth(os.environ["PIHOLE_PASSWORD"])
    async with AsyncPiHole("http://pi.hole", auth=auth) as api:
        summary, top = await asyncio.gather(
            api.stats.summary(),
            api.stats.top_domains(blocked=True, count=5),
        )
        print(f"{summary.queries.percent_blocked:.1f}% of queries blocked")
        for domain in top.domains:
            print(f"{domain.count:>6}  {domain.domain}")


asyncio.run(main())
```

gravitywell runs on asyncio.

## Closing an async client

Leave the `async with` block, or call `await api.aclose()`, to log out. An app that runs all day creates one client at startup and closes it at shutdown, as [Keeping one client for an app](connecting.md#keeping-one-client-for-an-app) shows.

## Sending requests at once

To send several requests at once, use `asyncio.gather()` or a task group:

<!-- docs_src/async_clients/concurrent.py -->
```python
import asyncio
import os

from gravitywell import AsyncPiHole, PiHoleAuth


async def main() -> None:
    async with AsyncPiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
        # Three requests at once. They share one login: the first logs in, the others wait for it.
        blocking, summary, health = await asyncio.gather(
            api.dns.blocking(),
            api.stats.summary(),
            api.insights.check_health(),
        )
        print(blocking.blocking, summary.queries.total, health.findings)


asyncio.run(main())
```

They share one login: the first request logs in, and the others wait for it.

## Downloading a backup

A Teleporter backup arrives as a stream of bytes. `await` the method to start the download, then iterate over its chunks with `async for`:

<!-- docs_src/async_clients/streaming.py -->
```python
import asyncio
import os
from pathlib import Path

from gravitywell import AsyncPiHole, PiHoleAuth


async def main() -> None:
    async with AsyncPiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
        with Path("pihole-backup.zip").open("wb") as file:
            async for chunk in await api.teleporter.export():
                file.write(chunk)


asyncio.run(main())
```

> [!NOTE]
> Give each client its own `PiHoleAuth`, sync or async: an auth holds one client's session.
