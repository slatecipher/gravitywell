import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    # What did the tablet ask for that a blocklist blocked?
    page = api.queries.log(client_ip="192.168.1.50", upstream="blocklist")
    for query in page.queries:
        print(query.time, query.domain, query.status)
