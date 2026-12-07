from contextlib import ExitStack

from gravitywell import PiHole, PiHoleAuth, combine_stats
from gravitywell.config import load_configs

with ExitStack() as stack:
    apis = [
        stack.enter_context(PiHole(saved.url, auth=PiHoleAuth(saved.password), verify=saved.verify))
        for saved in load_configs()
    ]
    stats = combine_stats(*apis)

print(f"{stats.queries.total:,} queries, {stats.queries.percent_blocked:.1f}% blocked")
print(f"{stats.active_clients} devices, blocking {'on' if stats.blocking else 'off somewhere'}")
for pihole in stats.piholes:
    hours = pihole.uptime / 3_600_000  # FTL's uptime is in milliseconds.
    print(f"{pihole.host}: {pihole.summary.queries.total:,} queries, up {hours:.1f} h")
for failure in stats.failed:
    print(f"{failure.host}: {failure.error}")
