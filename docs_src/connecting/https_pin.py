import os

from gravitywell import PiHole, PiHoleAuth
from gravitywell.tls import pihole_key

# The pin `gravitywell trust 192.168.1.2` printed: the SHA-256 of the certificate's public key.
verify = pihole_key("SPrzwT0c/K2z38GILZ68pcT6cCLeKBXAgvPwhpC61YQ=")

auth = PiHoleAuth(os.environ["PIHOLE_PASSWORD"])
with PiHole("https://192.168.1.2", auth=auth, verify=verify) as api:
    print(api.dns.blocking().blocking)
