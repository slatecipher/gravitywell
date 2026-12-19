import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    # The router at 192.168.1.1 names the devices of 192.168.1.0/24, in the domain `lan`.
    api.config.add_reverse_server("192.168.1.0/24", "192.168.1.1", domain="lan")
