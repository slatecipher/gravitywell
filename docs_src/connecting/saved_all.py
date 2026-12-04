from gravitywell import PiHole, PiHoleAuth
from gravitywell.config import load_configs

pi_holes = load_configs()
# The secondary is None when none is saved.
for config in filter(None, (pi_holes.primary, pi_holes.secondary)):
    with PiHole(config.url, auth=PiHoleAuth(config.password), verify=config.verify) as api:
        print(config.url, api.dns.blocking().blocking)
