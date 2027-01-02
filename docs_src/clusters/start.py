import os

from gravitywell import PiHole, PiHoleAuth
from gravitywell.tls import pihole_key

URL = "https://192.168.1.2"
auth = PiHoleAuth(os.environ["PIHOLE_PRIMARY_PASSWORD"])  # the web interface password

with PiHole(URL, auth=auth, verify=pihole_key(os.environ["PIHOLE_PRIMARY_PIN"])) as first:
    first.cluster.create(URL)
