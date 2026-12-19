import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    api.domains.move(
        "ads.example.com", from_type="deny", from_kind="exact", to_type="allow", to_kind="exact"
    )
    api.domains.delete("allow", "exact", "ads.example.com")
