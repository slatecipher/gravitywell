# Clusters

A cluster is a few Pi-holes that keep each other's settings, groups, lists, rules and clients the same. Change something on one, and the others follow. Pi-hole does the syncing itself, and `api.cluster` sets it up and shows how it's doing.

Each Pi-hole keeps the settings of its own machine, such as its DNS port. Whether blocking is on is its own too, so [pause each one](blocking.md#pausing-every-pi-hole).

## Starting a cluster

To start a cluster, call `create()` on the Pi-hole whose settings you want to keep, with its own URL as the others reach it:

<!-- docs_src/clusters/start.py -->
```python
import os

from gravitywell import PiHole, PiHoleAuth
from gravitywell.tls import pihole_key

URL = "https://192.168.1.2"
auth = PiHoleAuth(os.environ["PIHOLE_PRIMARY_PASSWORD"])  # the web interface password

with PiHole(URL, auth=auth, verify=pihole_key(os.environ["PIHOLE_PRIMARY_PIN"])) as first:
    first.cluster.create(URL)
```

`gravitywell trust 192.168.1.2` prints the pin of a Pi-hole's certificate. See [Pinning its key](connecting.md#pinning-its-key).

FTL restarts to apply it, so DNS and the API pause for a few seconds.

## Joining a cluster

To add another Pi-hole, connect to that one, and give it the URL, password and pin of a Pi-hole in the cluster:

<!-- docs_src/clusters/join.py -->
```python
import os

from gravitywell import PiHole, PiHoleAuth
from gravitywell.tls import pihole_key

first_password = os.environ["PIHOLE_PRIMARY_PASSWORD"]
first_pin = os.environ["PIHOLE_PRIMARY_PIN"]
auth = PiHoleAuth(os.environ["PIHOLE_SECONDARY_PASSWORD"])  # the web interface password
verify = pihole_key(os.environ["PIHOLE_SECONDARY_PIN"])

with PiHole("https://192.168.1.3", auth=auth, verify=verify) as second:
    second.cluster.join("https://192.168.1.2", first_password, pin=first_pin)
```

Joining has stricter rules than other changes:

- **Both Pi-holes need HTTPS,** as a password crosses the network. `join()` raises `ArgumentError`, before sending it, if the client's own URL isn't `https://`.
- **Both passwords are the web interface's.** An application password gets a 403.
- **The pin proves which Pi-hole gets the password.** `api.cluster.status().cluster.node.pin` shows it too, once the cluster has started.
- **Two-factor codes go in `totp=`,** if the Pi-hole in the cluster asks for one.

> [!WARNING]
> Joining replaces the joining Pi-hole's own settings, groups, lists, rules and clients with the cluster's. [Back it up](maintenance.md#backing-up-a-pi-hole) first.

### Finding a cluster

To find the address of a cluster on your network, call `discover()`:

<!-- docs_src/clusters/discover.py -->
```python
import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    for node in api.cluster.discover().nodes:
        print(node.url)
```

Only Pi-holes with clustering on answer, and only from the same network segment.

## Checking a cluster

To see whether every Pi-hole in a cluster is up, call `status()` on any of them:

<!-- docs_src/clusters/status.py -->
```python
import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    cluster = api.cluster.status().cluster
    print(f"Led by {cluster.leader}")
    for peer in cluster.peers:
        print(peer.url, "up" if peer.reachable else f"down: {peer.error}", peer.last_seen)
```

`peers` lists every member, and `is_self` marks the one that answered. Each is as that Pi-hole last saw it, so one may show as down for a few seconds after a restart.

Outside a cluster, `enabled` is `False` and `peers` is empty.

## Leaving a cluster

To take a Pi-hole out of its cluster, call `leave()` on it:

<!-- docs_src/clusters/leave.py -->
```python
import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    api.cluster.leave()
```

The Pi-hole tells the others, then restarts FTL. It keeps the settings and lists it has. It needs the web interface password too.

> [!NOTE]
> `create()`, `join()` and `leave()` aren't AI tools, so a model can only look at a cluster.
