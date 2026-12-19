import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    kids = api.groups.add("Kids", comment="Stricter rules").groups[0]

    # Group 0 is Default: the tablet keeps the usual blocking too.
    api.clients.add("192.168.1.50", comment="Tablet", groups=[0, kids.id])

    api.domains.add("deny", "regex", r"(\.|^)videos\.example$", groups=[kids.id])
