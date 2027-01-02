import os

from gravitywell import PiHole, PiHoleAuth
from gravitywell.tls import pihole_key

first_password = os.environ["PIHOLE_PRIMARY_PASSWORD"]
first_pin = os.environ["PIHOLE_PRIMARY_PIN"]
auth = PiHoleAuth(os.environ["PIHOLE_SECONDARY_PASSWORD"])  # the web interface password
verify = pihole_key(os.environ["PIHOLE_SECONDARY_PIN"])

with PiHole("https://192.168.1.3", auth=auth, verify=verify) as second:
    second.cluster.join("https://192.168.1.2", first_password, pin=first_pin)
