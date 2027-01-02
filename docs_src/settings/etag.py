import os

from gravitywell import PiHole, PiHoleAuth
from httpx2 import HTTPStatusError

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    current = api.config.upstreams()
    try:
        api.config.set_upstreams([*current.servers, "9.9.9.9"], etag=current.etag)
    except HTTPStatusError as error:
        if error.response.status_code != 412:
            raise
        print("The servers changed in the meantime: read them again.")
