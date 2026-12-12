import os

import httpx2
from clientx import ArgumentError, StatusError
from gravitywell import PiHole, PiHoleAuth
from gravitywell.models import ErrorResponse

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    try:
        api.config.add_dns_record("192.168.1.10", "nas.lan")
    except StatusError as error:
        if error.response.status_code == 403:
            print("Turn on webserver.api.app_sudo to change settings with an application password.")
        elif isinstance(error.body, ErrorResponse):
            # Pi-hole's reason, such as a record that exists already.
            print(error.body.error.message)
    except httpx2.RequestError as error:
        print(f"Couldn't reach the Pi-hole: {error}")

    try:
        api.groups.delete("Default")
    except ArgumentError as error:
        print(error)  # gravitywell refused, and deleted nothing
