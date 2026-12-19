import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    first = api.queries.log(upstream="blocklist", count=50)
    if first.records_filtered > 50:
        second = api.queries.log(upstream="blocklist", count=50, start=50, cursor=first.cursor)
