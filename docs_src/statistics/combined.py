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
