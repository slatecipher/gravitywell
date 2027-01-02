import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    api.dns.allow_domain("example.com", client="192.168.1.50", timer=600)  # for ten minutes

    api.dns.cancel_allowed_domain("example.com", client="192.168.1.50")  # blocked again now
