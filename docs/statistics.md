# Statistics and the query log

A Pi-hole keeps the last 24 hours of queries in memory, which `api.stats`, `api.history` and `api.queries` read. It also keeps every query in its query database, 91 days of them by default:

- **`api.stats.database` and `api.history.database`** read the database over a [time range](#looking-further-back).
- **`api.queries.log(disk=True)`** reads the database's query log.

## Seeing what was blocked today

To see how much the Pi-hole blocked, and for whom, read its summary and top lists:

<!-- docs_src/statistics/summary.py -->
```python
import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    summary = api.stats.summary()
    print(f"{summary.queries.total:,} queries, {summary.queries.percent_blocked:.1f}% blocked")
    print(f"{summary.gravity.domains_being_blocked:,} domains on the blocklists")

    for client in api.stats.top_clients(count=5).clients:
        print(f"{client.count:>6}  {client.name or client.ip}")
```

| Method | What it counts |
|---|---|
| `api.stats.summary()` | Queries, by result, record type and reply. Clients, and the blocklists' domains. |
| `api.stats.top_domains(blocked=False, count=10)` | The most queried domains. With `blocked=True`, the most blocked. |
| `api.stats.top_clients(blocked=False, count=10)` | The clients that sent the most queries. |
| `api.stats.upstreams()` | Where queries went: blocked, cached, or each upstream server. |
| `api.stats.query_types()` | Queries by record type, such as `A` or `HTTPS`. |
| `api.stats.recent_blocked(count=1)` | The most recently blocked domains, newest first. |

> [!NOTE]
> The Pi-hole's privacy level, `misc.privacylevel`, can hide domains or clients. The top lists are then empty, and their totals `None`. The domains and clients its settings exclude are left out too.

## Combining several Pi-holes' statistics

A network with two Pi-holes splits its queries between them, so each Pi-hole counts only its share. To see the whole network's last 24 hours, combine them with `combine_stats()`:

<!-- docs_src/statistics/combined.py -->
```python
from contextlib import ExitStack

from gravitywell import PiHole, PiHoleAuth, combine_stats
from gravitywell.config import load_config

with ExitStack() as stack:
    apis = [
        stack.enter_context(
            PiHole(saved.url, auth=PiHoleAuth(saved.password), name=saved.name, verify=saved.verify)
        )
        for saved in load_config()
    ]
    stats = combine_stats(*apis)

print(f"{stats.queries.total:,} queries, {stats.queries.percent_blocked:.1f}% blocked")
print(f"{stats.active_clients} devices, blocking {'on' if stats.blocking else 'off somewhere'}")
for pihole in stats.piholes:
    hours = pihole.ftl_uptime_ms / 3_600_000
    print(f"{pihole.name}: {pihole.summary.queries.total:,} queries, up {hours:.1f} h")
for failure in stats.failed:
    print(f"{failure.name}: {failure.error}")
```

For `AsyncPiHole` clients, `acombine_stats()` asks them all at once.

Each figure is combined the way it can be:

- **`queries`:** added up. `percent_blocked` comes from the sums: 50% of 100 queries and 0% of 300 make 12.5%.
- **`active_clients`:** each device counted once, by IP address, though most use several Pi-holes.
- **`history`:** the 10-minute slots of the [activity](#seeing-activity-over-time), added up slot by slot.
- **`blocking`:** `True` only if every Pi-hole that answered is blocking.
- **`piholes`:** what doesn't add up, for each Pi-hole, such as its `name`, `summary` and `ftl_uptime_ms`.
- **`failed`:** each Pi-hole that didn't answer, with its `error`. If none answered, `combine_stats()` raises the first one's error.

Unique domains and the top lists aren't combined. A domain two Pi-holes saw would count twice, and a top list stops at `count`.

> [!NOTE]
> After a restart, a Pi-hole reads the last 24 hours back from its database for a while, so its counts are low. `ftl_uptime_ms` shows a recent restart.

## Seeing activity over time

To graph the queries over the last 24 hours, as the web interface does, read them in 10-minute slots:

<!-- docs_src/statistics/activity.py -->
```python
import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    for slot in api.history.activity().history[-6:]:  # the last hour
        print(f"{slot.timestamp:%H:%M}  {slot.total:>5} queries, {slot.blocked:>4} blocked")
```

`api.history.clients()` counts each client's queries in the same slots. It names the busiest clients, and counts the rest under `others`.

## Looking further back

To read more than the last 24 hours, call a `database` method with a `TimeRange`:

<!-- docs_src/statistics/time_range.py -->
```python
import os
from datetime import UTC, datetime, timedelta

from gravitywell import PiHole, PiHoleAuth
from gravitywell.models import TimeRange

last_week = TimeRange(start=datetime.now(UTC) - timedelta(days=7))  # `until` is now by default

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    summary = api.stats.database.summary(last_week)
    print(f"{summary.sum_queries:,} queries last week, {summary.percent_blocked:.1f}% blocked")

    for domain in api.stats.database.top_domains(last_week, blocked=True).domains:
        print(f"{domain.count:>6}  {domain.domain}")
```

`until` is now by default. Both times need a timezone, such as `datetime.now(UTC)`. A time without one raises `pydantic.ValidationError`.

The `database` methods mirror the in-memory ones:

- **`api.stats.database`:** `summary()`, `top_domains()`, `top_clients()`, `upstreams()`, `query_types()`.
- **`api.history.database`:** `activity()`, `clients()`.

> [!NOTE]
> The database gets each query within about a minute, so the last minute may be missing.

## Searching the query log

To see a device's or a domain's queries, and what the Pi-hole did with each, filter the query log:

<!-- docs_src/statistics/query_log.py -->
```python
import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    # What did the tablet ask for that a blocklist blocked?
    page = api.queries.log(client_ip="192.168.1.50", upstream="blocklist")
    for query in page.queries:
        print(query.time, query.domain, query.status)
```

The filters combine, and `api.queries.suggestions()` lists the values each takes:

- **`domain`, `client_ip`, `client_name`, `upstream`:** an exact match, or `*` as a wildcard, such as `*.doubleclick.net`.
- **`upstream`:** also `blocklist` for every blocked query, `cache`, or `permitted`.
- **`status`, `reply`, `dnssec`, `query_type`:** the Pi-hole's values, such as `status="GRAVITY"`.
- **`time_range=`:** a `TimeRange`, with `disk=True` to read the database.

### Reading the next page

The log returns `count` queries at a time, 100 by default and at most 10,000. For the next page, pass `start` and the first page's `cursor`:

<!-- docs_src/statistics/query_log_pages.py -->
```python
import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    first = api.queries.log(upstream="blocklist", count=50)
    if first.records_filtered > 50:
        second = api.queries.log(upstream="blocklist", count=50, start=50, cursor=first.cursor)
```

`records_filtered` says how many queries match. The `cursor` keeps newer queries from shifting later pages.

### What each status means

A query's `status` says what the Pi-hole did with it:

| `status` | What the Pi-hole did |
|---|---|
| `GRAVITY` | Blocked: on a blocklist. |
| `DENYLIST`, `REGEX` | Blocked: an exact or regex deny rule. |
| `GRAVITY_CNAME`, `DENYLIST_CNAME`, `REGEX_CNAME` | Blocked: an alias in the reply was blocked. |
| `EXTERNAL_BLOCKED_IP`, `EXTERNAL_BLOCKED_NULL`, `EXTERNAL_BLOCKED_NXRA`, `EXTERNAL_BLOCKED_EDE15` | Blocked by the upstream server. |
| `FORWARDED` | Answered by an upstream server. |
| `CACHE`, `CACHE_STALE` | Answered from the cache. |
| `SPECIAL_DOMAIN` | Answered by the Pi-hole itself, as a special domain. |
| `DBBUSY` | Blocked: the gravity database was busy. |
| `RETRIED`, `RETRIED_DNSSEC`, `IN_PROGRESS`, `UNKNOWN` | Retried, still in progress, or not known. |
