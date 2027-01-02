# Pi-hole compatibility

gravitywell works with **Pi-hole v6** and its REST API. Pi-hole v5 and older had another interface, which gravitywell doesn't support.

## The release it's modeled on

gravitywell's endpoints were modeled on, and tested against, Pi-hole core v6.7, web v6.6.2 and FTL v6.9.1. To compare a Pi-hole with them, read `gravitywell.PIHOLE_VERSIONS`:

<!-- docs_src/compatibility/versions.py -->
```python
import os

from gravitywell import PIHOLE_VERSIONS, PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    ftl = api.info.version().version.ftl.local.version
    tested = PIHOLE_VERSIONS["ftl"]  # v6.9.1
    if ftl != tested:
        print(f"This Pi-hole runs FTL {ftl}; gravitywell was tested against FTL {tested}.")
```

FTL serves the API, so its version matters most.

## Using another Pi-hole v6 release

Other v6 releases work too, as long as the fields gravitywell reads stay the same:

- **A field a release adds** changes nothing: each model ignores the fields it doesn't use.
- **A field a release removes or changes** raises `pydantic.ValidationError` from the method that returns it. Please [open an issue](https://github.com/slatecipher/gravitywell/issues) with the Pi-hole's versions.

Each Pi-hole serves the API specification of its own release, at `http://pi.hole/api/docs`.

> [!NOTE]
> Where Pi-hole's specification and FTL disagree, gravitywell accepts what FTL sends. For a DNS server that isn't running, FTL sends the blocking status `failure`, while the specification says `failed`.

## What it covers

| Pi-hole API | gravitywell |
|---|---|
| `/api/auth` | `PiHoleAuth` logs in and out. `api.sessions` lists and deletes sessions. |
| `/api/action` | `api.action` |
| `/api/clients` | `api.clients` |
| `/api/cluster` | `api.cluster` |
| `/api/config` | `api.config`, for [the settings it covers](settings.md#changing-other-settings). |
| `/api/dhcp` | `api.dhcp` |
| `/api/dns` | `api.dns` |
| `/api/domains` | `api.domains` |
| `/api/groups` | `api.groups` |
| `/api/history` | `api.history` |
| `/api/info` | `api.info` |
| `/api/lists` | `api.lists` |
| `/api/logs` | `api.logs` |
| `/api/network` | `api.network` |
| `/api/padd` | `api.padd` |
| `/api/queries` | `api.queries` |
| `/api/search` | `api.search` |
| `/api/stats` | `api.stats` |
| `/api/teleporter` | `api.teleporter`, for Python code only. |

## What it leaves out

| Endpoint | Why |
|---|---|
| `GET /api/auth` | It returns the session ID and CSRF token, which a tool would hand to a model. `PiHoleAuth` manages the session. |
| `GET /api/info/client` | It echoes the request's headers, the session among them. |
| `GET /api/info/login` | `api.dns.blocking()` gives the DNS server's state already. |
| `/api/auth/app`, `/api/auth/totp` | They create credentials, which belong in the web interface. |
| `/api/config`, beyond the settings `api.config` covers | Settings such as the web server's and the passwords could lock you out. |
| `/api/cluster/enroll` | It returns the cluster's secret. `api.cluster.join()` has the Pi-hole call it. |
| `/api/cluster/lists`, `/api/cluster/leases` | The Pi-holes in a cluster copy data from each other with them. |
| `/api/endpoints`, `/api/docs` | They describe the API itself. |
| `POST /api/action/flush/arp` | An older name for `POST /api/action/flush/network`. |

gravitywell can't send two-factor codes. With two-factor authentication on, log in with an [application password](connecting.md#using-an-application-password).
