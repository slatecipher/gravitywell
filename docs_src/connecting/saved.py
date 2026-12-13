from gravitywell import PiHole, PiHoleAuth
from gravitywell.config import load_config

# The saved primary, or `.secondary`, which is None when none is saved.
config = load_config().primary

with PiHole(config.url, auth=PiHoleAuth(config.password), verify=config.verify) as api:
    print(api.dns.blocking().blocking)
