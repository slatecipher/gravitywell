import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    for client in ("192.168.1.50", "192.168.1.51"):
        api.dns.set_blocking(False, client=client, timer=1800)
