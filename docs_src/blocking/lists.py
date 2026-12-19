import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    api.lists.add("block", "https://example.com/hosts.txt", comment="Example blocklist")

    update = api.action.update_gravity()  # can take minutes
    print("Gravity updated" if update.succeeded else update.output)
