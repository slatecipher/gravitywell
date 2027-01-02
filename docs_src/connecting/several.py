import os

from gravitywell import PiHole, PiHoleAuth

# Each Pi-hole has its own application password, and each client its own PiHoleAuth.
upstairs_auth = PiHoleAuth(os.environ["PIHOLE_UPSTAIRS_PASSWORD"])
garage_auth = PiHoleAuth(os.environ["PIHOLE_GARAGE_PASSWORD"])

with (
    PiHole("http://192.168.1.2", auth=upstairs_auth, name="upstairs") as upstairs,
    PiHole("http://192.168.1.3", auth=garage_auth, name="garage") as garage,
):
    # Devices send their queries to any of the Pi-holes, so pause blocking on each: a domain one
    # lets through, another would still block.
    for api in (upstairs, garage):
        print(api.name, api.dns.set_blocking(False, timer=300).blocking)
# Leaving the block logged out of each.
