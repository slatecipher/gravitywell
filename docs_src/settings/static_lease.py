import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    api.config.add_static_lease("12:34:56:78:9a:bc", "192.168.1.50", hostname="tablet")
