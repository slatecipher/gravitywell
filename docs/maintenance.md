# Health and maintenance

## Checking the Pi-hole's health

To find out what's wrong with a Pi-hole, in plain words, call `api.insights.check_health()`:

<!-- docs_src/maintenance/health.py -->
```python
import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    report = api.insights.check_health()
    for finding in report.findings:  # in plain words, the most urgent first
        print(f"- {finding}")
    if not report.findings:
        print("Nothing to fix.")
```

It lists the most urgent findings first. It checks:

- **DNS and blocking:** DNS that isn't running, blocking that's off, and blocklists with no domains.
- **Lists:** lists that failed to download, or haven't downloaded yet.
- **The Pi-hole's own diagnosis:** the problems on its diagnosis page.
- **The machine:** a hot CPU, RAM 90% used, or a load at or above its cores.
- **Updates:** new releases of Pi-hole's core, web interface or FTL.

The report also holds the details behind each finding, such as `messages`, `updates` and `problem_lists`.

### Taking a quick look

For the Pi-hole's state at a glance, as the PADD dashboard shows it, read `api.padd.summary()`:

<!-- docs_src/maintenance/padd.py -->
```python
import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    padd = api.padd.summary()
    print(f"Blocking {padd.blocking}, {padd.queries.percent_blocked:.1f}% of queries blocked")
    print(f"Top blocked: {padd.top_blocked}, CPU at {padd.sensors.cpu_temp}")
```

It holds the blocking status, the last 24 hours' queries, the top domains and client, and the machine's load, memory and temperature. `full=True` adds the network interfaces and the versions.

## Reading the Pi-hole's details

Each of these returns one part of what the Pi-hole knows about itself:

| Method | What it returns |
|---|---|
| `api.info.version()` | The installed versions of core, web and FTL, and the newest of each, as `remote`. |
| `api.info.messages()`, `message_count()` | The problems on the Pi-hole's diagnosis page. `delete_messages(ids)` clears them. |
| `api.info.system()` | The machine's uptime, memory, processes and CPU use. |
| `api.info.host()` | Its operating system and hardware model. |
| `api.info.sensors()` | Its hardware sensors and CPU temperature. |
| `api.info.ftl()` | FTL's privacy level and resource use. |
| `api.info.database()` | The query database's size, and how many queries it holds. |
| `api.info.metrics()` | FTL's DNS cache, reply and DHCP counters. |

## Following a log

To read the Pi-hole's logs, or follow one as it's written, pass the `next_id` of the last call:

<!-- docs_src/maintenance/logs.py -->
```python
import os
import time

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    log = api.logs.ftl(lines=20)  # the newest 20 lines
    while True:
        for line in log.log:
            print(line.timestamp, line.prio or "", line.message)
        time.sleep(5)
        next_id = log.next_id
        log = api.logs.ftl(next_id=next_id)  # only the lines written since
        if log.next_id < next_id:  # FTL restarted, and its log started over
            log = api.logs.ftl()
```

- **`api.logs.dnsmasq()`, `ftl()`, `webserver()`:** the DNS resolver's, FTL's and the web server's logs. The Pi-hole keeps the last 512 lines of each.
- **`lines=`:** only the newest few lines.
- **`next_id=`:** only the lines written since the call that returned it.

> [!NOTE]
> With `debug.api` on, FTL logs each request's session ID. FTL 6.9 and older also log CSRF tokens and the password hash. gravitywell replaces each with `<redacted>`, so a log never hands a session or a hash to a script or a model.

## Running maintenance actions

Each action under `api.action` changes something at once, so its AI tool is marked destructive:

| Method | What it does |
|---|---|
| `api.action.update_gravity()` | Downloads every enabled list again, and rebuilds the database of their domains. It waits up to 10 minutes, and returns the output and whether it `succeeded`. |
| `api.action.restart_dns()` | Restarts FTL: DNS and the API pause for a few seconds. Sessions survive it. |
| `api.action.flush_logs()` | Deletes the last 24 hours of queries, from memory and the database, and the DNS resolver's log. |
| `api.action.flush_network()` | Forgets every device in the Pi-hole's network table. |

## Seeing the devices on your network

To see which devices use the Pi-hole, with their makers and addresses, list its network table:

<!-- docs_src/maintenance/devices.py -->
```python
import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    for device in api.network.devices(max_devices=20).devices:
        addresses = ", ".join(address.ip for address in device.ips)
        print(f"{device.mac_vendor:<20} {device.num_queries:>6} queries  {addresses}")
```

The most recently active come first. `api.network.delete_device(device_id)` removes one.

| Method | What it returns |
|---|---|
| `api.network.gateway()`, `interfaces()`, `routes()` | The Pi-hole machine's gateways, interfaces and routes. |
| `api.dhcp.leases()` | The addresses the Pi-hole's DHCP server has leased. `delete_lease(ip)` ends one. |

To give a device the same address every time, add a [static lease](settings.md#giving-a-device-a-fixed-address).

## Ending sessions apps left open

A Pi-hole allows only a few sessions. To free the ones apps left open, list them and delete the idle ones:

<!-- docs_src/maintenance/sessions.py -->
```python
import os
from datetime import UTC, datetime, timedelta

from gravitywell import PiHole, PiHoleAuth

idle_since = datetime.now(UTC) - timedelta(hours=1)

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    for session in api.sessions.list().sessions:
        if session.app and not session.current_session and session.last_active < idle_since:
            api.sessions.delete(session.id)  # an app's session, idle for an hour
```

Each session has its number, when it logged in and was last active, its address and user agent. `current_session` marks this client's.

The list never holds session IDs, so it's safe to show. Both methods need [`app_sudo`](connecting.md#turning-on-app_sudo) with an application password.

## Backing up a Pi-hole

To back up a Pi-hole, write its Teleporter archive to a file as it arrives. Give a password, and the Pi-hole encrypts it:

<!-- docs_src/maintenance/backup.py -->
```python
import os
from pathlib import Path

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    with Path("pihole-backup.zip.enc").open("wb") as file:
        for chunk in api.teleporter.export(password=os.environ["BACKUP_PASSWORD"]):
            file.write(chunk)
```

The archive holds the Pi-hole's settings, groups, lists, rules and clients, its DHCP leases, and its network table. It also holds the password hashes and the two-factor secret, which is why to encrypt it.

> [!WARNING]
> Without its password, an encrypted backup can't be restored. Keep the password apart from the backup, and don't reuse the Pi-hole's own.

### Backing up without a password

For a zip archive that other programs can open, leave the password out:

<!-- docs_src/maintenance/backup_plain.py -->
```python
import os
from pathlib import Path

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    # The archive holds password hashes: keep it as safe as a password.
    with Path("pihole-backup.zip").open("wb") as file:
        for chunk in api.teleporter.export():
            file.write(chunk)
```

> [!WARNING]
> Anyone who can read this file gets the password hashes and the two-factor secret. Keep it as safe as a password.

### Restoring a backup

To restore an archive, pass its bytes and its password to `api.teleporter.restore()`:

<!-- docs_src/maintenance/restore.py -->
```python
import os
from pathlib import Path

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    archive = Path("pihole-backup.zip.enc").read_bytes()
    restored = api.teleporter.restore(archive, password=os.environ["BACKUP_PASSWORD"])
    print("\n".join(restored.files))
```

A restore overwrites what's there, and restarts FTL. For a backup without a password, leave `password=` out. It also takes Pi-hole v5's `.tar.gz` backups.

If the password is wrong, the Pi-hole answers 400 and restores nothing.

### Restoring part of a backup

To keep some of what the Pi-hole has now, choose what to restore with `RestoreParts`:

<!-- docs_src/maintenance/restore_parts.py -->
```python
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
```

Backing up and restoring both need [`app_sudo`](connecting.md#turning-on-app_sudo) with an application password. Neither is an AI tool, so they're out of a model's reach.
