from gravitywell import PiHole, PiHoleAuth
from gravitywell.config import load_config

config = load_config()["upstairs"]

with PiHole(config.url, auth=PiHoleAuth(config.password), verify=config.verify) as api:
    print(api.dns.blocking().blocking)
