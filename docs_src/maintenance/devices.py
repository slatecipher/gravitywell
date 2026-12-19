import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    for device in api.network.devices(max_devices=20).devices:
        addresses = ", ".join(address.ip for address in device.ips)
        print(f"{device.mac_vendor:<20} {device.num_queries:>6} queries  {addresses}")
