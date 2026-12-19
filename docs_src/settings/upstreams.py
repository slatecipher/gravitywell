import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    print(api.config.upstreams().servers)

    api.config.set_upstreams(["9.9.9.9", "149.112.112.112"])  # Quad9, replacing the list
