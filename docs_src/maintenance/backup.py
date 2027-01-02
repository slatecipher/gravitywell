import os
from pathlib import Path

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    with Path("pihole-backup.zip.enc").open("wb") as file:
        for chunk in api.teleporter.export(password=os.environ["BACKUP_PASSWORD"]):
            file.write(chunk)
