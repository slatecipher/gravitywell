from gravitywell import PiHole, PiHoleAuth
from gravitywell.config import load_configs

# The primary, then the secondary if one is saved.
for config in load_configs():
    with PiHole(config.url, auth=PiHoleAuth(config.password), verify=config.verify) as api:
        print(config.url, api.dns.blocking().blocking)
