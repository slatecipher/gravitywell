import os
from pathlib import Path

from gravitywell import PiHole, PiHoleAuth
from gravitywell.models import GravityTables, RestoreParts

# Restore the rules, lists and groups, but keep this Pi-hole's settings, leases and clients.
tables = GravityTables(client=False, client_by_group=False)
parts = RestoreParts(config=False, dhcp_leases=False, gravity=tables)

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    archive = Path("pihole-backup.zip.enc").read_bytes()
    api.teleporter.restore(archive, parts, password=os.environ["BACKUP_PASSWORD"])
