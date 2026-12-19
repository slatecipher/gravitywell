import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    for subscribed in api.lists.list("block").lists:
        print(f"{subscribed.number:>9,} domains  status {subscribed.status}  {subscribed.address}")
