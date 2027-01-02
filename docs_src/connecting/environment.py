from gravitywell import PiHole, PiHoleAuth
from gravitywell.config import load_env

# The one PIHOLE_URL names, then the one PIHOLE_SECONDARY_URL does, if it's set.
for config in load_env():
    with PiHole(config.url, auth=PiHoleAuth(config.password), verify=config.verify) as api:
        print(config.url, api.dns.blocking().blocking)
