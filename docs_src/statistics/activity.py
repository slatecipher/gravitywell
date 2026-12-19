import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    for slot in api.history.activity().history[-6:]:  # the last hour
        print(f"{slot.timestamp:%H:%M}  {slot.total:>5} queries, {slot.blocked:>4} blocked")
