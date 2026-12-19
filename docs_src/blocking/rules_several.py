import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    result = api.domains.add("allow", "exact", ["cdn.example.com", "login.example.com"])
    if result.processed:
        for failure in result.processed.errors:
            print(f"{failure.item}: {failure.error}")
