import os
from pathlib import Path

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    archive = Path("pihole-backup.zip.enc").read_bytes()
    restored = api.teleporter.restore(archive, password=os.environ["BACKUP_PASSWORD"])
    print("\n".join(restored.files))
