from gravitywell import PiHole, PiHoleAuth
from gravitywell.config import load_config

# A saved Pi-hole: the primary by default, or "secondary".
config = load_config("secondary")

with PiHole(config.url, auth=PiHoleAuth(config.password), verify=config.verify) as api:
    print(api.dns.blocking().blocking)
