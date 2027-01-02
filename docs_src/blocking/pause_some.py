import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    api.dns.set_blocking(False, client="192.168.1.50", timer=1800)  # one device
    api.dns.set_blocking(False, group="Kids", timer=1800)  # every client in a group

    for override in api.dns.blocking().overrides:
        print(override.client or override.group, override.blocking, override.timer)

    api.dns.reset_blocking(client="192.168.1.50")  # follow the Pi-hole's own status again
