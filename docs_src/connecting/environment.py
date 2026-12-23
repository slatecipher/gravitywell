from gravitywell import PiHole, PiHoleAuth
from gravitywell.config import load_env

# The primary, then the secondary if the environment names one.
for config in load_env():
    with PiHole(config.url, auth=PiHoleAuth(config.password), verify=config.verify) as api:
        print(config.url, api.dns.blocking().blocking)
