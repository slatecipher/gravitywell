# Settings

`api.config` reads and changes the Pi-hole's settings. The settings that hold lists of entries, such as local DNS records, have methods of their own, since their entries are easy to get wrong by hand. `settings()` and `update()` cover the rest.

With an application password, every change needs [`app_sudo`](connecting.md#turning-on-app_sudo), or the Pi-hole answers `403`. Reading works without it.

## Naming a device on your network

To make a name such as `nas.lan` reach a device, add a local DNS record. To give it a second name, add a CNAME record:

<!-- docs_src/settings/local_dns.py -->
```python
import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    api.config.add_dns_record("192.168.1.10", "nas.lan")  # nas.lan answers 192.168.1.10
    api.config.add_cname_record("files.lan", "nas.lan")  # files.lan is an alias of nas.lan

    for record in api.config.dns_records().records:
        print(record.ip, " ".join(record.hostnames))
    for alias in api.config.cname_records().records:
        print(", ".join(alias.domains), "->", alias.target)
```

A CNAME record's target must be a name the Pi-hole knows itself, such as a local DNS record or a DHCP client's hostname. dnsmasq doesn't follow an alias to an upstream answer. `ttl=` sets the alias's time to live, in seconds.

> [!NOTE]
> `delete_dns_record()` and `delete_cname_record()` refuse, with an `ArgumentError`, to delete an entry that names other hostnames too. The web interface deletes such an entry whole.

## Choosing upstream DNS servers

The Pi-hole forwards each query it doesn't block or answer itself to its upstream servers. To use other servers, replace the list:

<!-- docs_src/settings/upstreams.py -->
```python
import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    print(api.config.upstreams().servers)

    api.config.set_upstreams(["9.9.9.9", "149.112.112.112"])  # Quad9, replacing the list
```

`set_upstreams()` replaces every server, so to add one, pass the current ones too, [with their `etag`](#keeping-someone-elses-change). A local resolver, such as unbound on port 5335, is `127.0.0.1#5335`. An encrypted server is a URI, such as `tls://dns.quad9.net@9.9.9.9`.

## Showing devices' names

To see devices' names rather than their IP addresses, send the network's reverse lookups to the router that hands out its addresses. This is a reverse server, formerly called conditional forwarding:

<!-- docs_src/settings/reverse_server.py -->
```python
import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    # The router at 192.168.1.1 names the devices of 192.168.1.0/24, in the domain `lan`.
    api.config.add_reverse_server("192.168.1.0/24", "192.168.1.1", domain="lan")
```

`reverse_servers()` lists them, and `delete_reverse_server(network, server)` deletes one.

## Giving a device a fixed address

When the Pi-hole is the network's DHCP server, a static lease gives a device the same IP address every time:

<!-- docs_src/settings/static_lease.py -->
```python
import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    api.config.add_static_lease("12:34:56:78:9a:bc", "192.168.1.50", hostname="tablet")
```

The lease applies from the device's next renewal, while the Pi-hole's DHCP server is on. `static_leases()` lists them, `delete_static_lease(hwaddr)` deletes one, and [`api.dhcp`](maintenance.md#seeing-the-devices-on-your-network) shows the leases handed out.

## Changing other settings

To read or change any other setting, such as how long the query database keeps queries, use `settings()` and `update()`:

<!-- docs_src/settings/settings.py -->
```python
import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    [setting] = api.config.settings("database.maxDBdays").settings
    print(setting.value, setting.default, setting.description)

    # All or none: an invalid value changes nothing, and raises with Pi-hole's reason.
    api.config.update({"database.maxDBdays": 30, "dns.dnssec": True})
```

- **`settings(key)`** reads a topic, such as `dns`, or one setting, such as `database.maxDBdays`. Each comes with its default, its allowed values, and Pi-hole's description.
- **`update(changes)`** changes several settings by dotted key, all or none. The Pi-hole rejects an invalid value with a `400` that names it.

They cover the settings that are safe to hand to a script or an AI model:

- **Topics:** `dns`, `dhcp`, `ntp`, `resolver`, `database`, `debug`.
- **Single settings:** `misc.privacylevel`, and three under `webserver.api`.
  - Settings: `excludeClients`, `excludeDomains`, `maxHistory`.

`update()` raises `ArgumentError`, before sending anything, for any other key, and for:

- **Settings that could break DNS.**
  - Settings: `dns.port`, `dns.interface`, `dns.upstreamCA`.
- **The lists that have methods of their own.**

The web server, the passwords and file paths are out of reach on purpose, since a change there could lock you out. Change them in the web interface.

> [!WARNING]
> Turning on the Pi-hole's DHCP server, `dhcp.active`, while the router serves DHCP too gives devices conflicting addresses. Turn the router's off first.

### Keeping someone else's change

Someone may change a setting, such as in the web interface, between your reading it and saving yours. To avoid overwriting their change, pass back the `etag` you read:

<!-- docs_src/settings/etag.py -->
```python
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
```

If the servers changed since, the Pi-hole answers 412 and saves nothing. `settings()` returns an `etag` for `update()` in the same way.

> [!NOTE]
> An `etag` from `settings("dns")` covers only the `dns` settings. `update()` raises `ArgumentError` for a change outside them.

### Changing a setting without the checks

Code that knows what it's changing, such as [`replicate()`](connecting.md#copying-a-primary-to-a-secondary), can call `update_unchecked(changes)`. It sends the same change without gravitywell's checks, so it takes any setting.

It isn't an AI tool, so a model never gets it.

> [!NOTE]
> The Pi-hole skips an unknown setting silently, which `update()` would have refused.

## Changes that restart FTL

Some changes restart FTL, the Pi-hole's DNS server and API, to apply them. DNS and the API then pause for a second or two:

| Method | Restarts FTL |
|---|---|
| `add_dns_record()`, `delete_dns_record()` | No |
| `add_cname_record()`, `delete_cname_record()` | Yes |
| `set_upstreams()` | Yes |
| `add_reverse_server()`, `delete_reverse_server()` | Yes |
| `add_static_lease()`, `delete_static_lease()` | Yes |
| `update()`, `update_unchecked()` | Once, if a setting it changes has `restarts_ftl` |
