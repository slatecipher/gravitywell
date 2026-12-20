from gravitywell import PiHole, PiHoleAuth
from gravitywell.config import load_config

for config in load_config():  # the primary, then the secondary
    with PiHole(config.url, auth=PiHoleAuth(config.password), verify=config.verify) as api:
        api.dns.set_blocking(False, timer=300)
