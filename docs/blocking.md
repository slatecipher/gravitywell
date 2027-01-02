# Blocking and allowing

A Pi-hole blocks a domain by answering its DNS queries itself, so the device asking never reaches it. What it blocks comes from:

- **Blocklists**, which it downloads by URL, and **allowlists**, which exempt their domains. See [Subscribing to a list](#subscribing-to-a-list).
- **Rules** you add for one domain or a pattern. See [Blocking or allowing a domain](#blocking-or-allowing-a-domain).
- **Groups**, which decide whose queries each list and rule applies to. See [Stricter rules for some devices](#stricter-rules-for-some-devices).

For each query, the Pi-hole checks the lists and rules of the client's groups in this order. The first match decides:

1. An allow rule, exact or regex: allowed.
2. An exact deny rule: blocked.
3. An allowlist's domain: allowed.
4. A blocklist's domain: blocked.
5. A regex deny rule: blocked.

A domain nothing matches is allowed.

## Pausing blocking

To let every domain through for a while, such as to test a site that breaks, turn blocking off with a timer:

<!-- docs_src/blocking/pause.py -->
```python
import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    api.dns.set_blocking(False, timer=300)  # every domain gets through for five minutes

    status = api.dns.blocking()
    print(status.blocking, status.timer)  # disabled 299.9

    api.dns.set_blocking(True)  # back on now, cancelling the timer
```

The Pi-hole turns blocking back on by itself when the timer ends. Without `timer=`, the change lasts until you change it again. It applies to every device that uses the Pi-hole, unless you [name one](#pausing-blocking-for-some-devices).

`api.dns.blocking()` reads the status:

- **`enabled` or `disabled`:** as set.
- **`failure`:** the Pi-hole's DNS server isn't running.
- **`unknown`:** the DNS server is starting.

`timer` is the seconds left before a timed change ends, or `None`.

> [!NOTE]
> From FTL 6.9.1, a timed change lives in memory only, so restarting FTL ends it. While it runs, the `dns.blocking.active` setting keeps its stored value. `api.dns.blocking()` shows the status in effect.

### Pausing blocking for some devices

To pause blocking for one device or group while the rest stay protected, name it:

<!-- docs_src/blocking/pause_some.py -->
```python
import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    api.dns.set_blocking(False, client="192.168.1.50", timer=1800)  # one device
    api.dns.set_blocking(False, group="Kids", timer=1800)  # every client in a group

    for override in api.dns.blocking().overrides:
        print(override.client or override.group, override.blocking, override.timer)

    api.dns.reset_blocking(client="192.168.1.50")  # follow the Pi-hole's own status again
```

Each call takes one client or one group. For several devices without a group, make a call for each:

<!-- docs_src/blocking/pause_several.py -->
```python
import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    for client in ("192.168.1.50", "192.168.1.51"):
        api.dns.set_blocking(False, client=client, timer=1800)
```

`client` is an IP address that the Pi-hole has seen, or a client set up with `api.clients.add()`, such as a subnet or a MAC address. The Pi-hole answers 404 for one it doesn't know.

> [!NOTE]
> Restarting FTL ends these changes, even those without a timer. And while blocking is off for everyone without a timer, turning it on for one client has no effect.

### Allowing a domain for a while

To let one device reach one blocked domain for a short time, allow it with a timer:

<!-- docs_src/blocking/allow_for_a_while.py -->
```python
import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    api.dns.allow_domain("example.com", client="192.168.1.50", timer=600)  # for ten minutes

    api.dns.cancel_allowed_domain("example.com", client="192.168.1.50")  # blocked again now
```

It covers only that exact domain. The Pi-hole must have seen a query for it, so try the domain on the device first. For a lasting exception, add a [rule](#blocking-or-allowing-a-domain).

### Pausing both Pi-holes

Devices may use either of two Pi-holes, so to pause blocking for the network, pause both:

<!-- docs_src/blocking/pause_both.py -->
```python
from gravitywell import PiHole, PiHoleAuth
from gravitywell.config import load_config

for config in load_config():  # the primary, then the secondary
    with PiHole(config.url, auth=PiHoleAuth(config.password), verify=config.verify) as api:
        api.dns.set_blocking(False, timer=300)
```

To pause both for one device, add `client="192.168.1.50"`. From Claude, the MCP server's `dns_set_blocking_on_both` tool does the same. See [Serving two Pi-holes](mcp.md#serving-two-pi-holes).

> [!NOTE]
> A [cluster](clusters.md) doesn't share whether blocking is on, so a pause stays on the Pi-hole you paused.

## Blocking or allowing a domain

To block a domain that a list misses, or allow one that a list blocks, add a rule:

<!-- docs_src/blocking/rules.py -->
```python
import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    api.domains.add("deny", "exact", "ads.example.com", comment="Banner ads")
    api.domains.add("deny", "regex", r"(\.|^)tracker\.example$")

    for rule in api.domains.list().domains:
        print(rule.type, rule.kind, rule.domain)
```

A rule's type is `allow` or `deny`, and its kind says what it matches:

- **`exact`:** one domain, such as `ads.example.com`, but not its subdomains.
- **`regex`:** every domain its regular expression finds. `(\.|^)example\.com$` matches `example.com` and all its subdomains.

A rule takes effect right away, with no gravity update.

### Adding several at once

`api.domains.add()` also takes a list. The Pi-hole saves each domain it can, and `processed` says why it refused the others, such as one that already has the rule:

<!-- docs_src/blocking/rules_several.py -->
```python
import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    result = api.domains.add("allow", "exact", ["cdn.example.com", "login.example.com"])
    if result.processed:
        for failure in result.processed.errors:
            print(f"{failure.item}: {failure.error}")
```

> [!NOTE]
> One invalid regex in a list refuses the whole list: the Pi-hole answers with a `400`, and saves none of it.

### Changing or removing a rule

To turn a deny rule into an allow rule, move it. To remove it, delete it by its domain, type and kind:

<!-- docs_src/blocking/rules_move.py -->
```python
import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    api.domains.move(
        "ads.example.com", from_type="deny", from_kind="exact", to_type="allow", to_kind="exact"
    )
    api.domains.delete("allow", "exact", "ads.example.com")
```

`api.domains.update()` changes a rule's comment, groups, or whether it's enabled. `api.domains.batch.delete()` deletes several rules in one call.

> [!NOTE]
> `update()` and `move()` replace a rule's settings, as Pi-hole does. A `comment` you leave out is removed, and `enabled` becomes `True`, so pass both again to keep them. Groups you leave out stay as they are.

## Subscribing to a list

To block the domains on a published blocklist, subscribe to it by URL, then update gravity:

<!-- docs_src/blocking/lists.py -->
```python
import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    api.lists.add("block", "https://example.com/hosts.txt", comment="Example blocklist")

    update = api.action.update_gravity()  # can take minutes
    print("Gravity updated" if update.succeeded else update.output)
```

A gravity update downloads every enabled list again and rebuilds the Pi-hole's database of their domains. A new list takes effect only after one. Pi-hole also runs one by itself once a week, by default.

An allowlist works the same way, added as `"allow"`.

### Checking a list's downloads

To see whether a list downloaded, read its `status`, with `number`, its count of domains:

<!-- docs_src/blocking/lists_status.py -->
```python
import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    for subscribed in api.lists.list("block").lists:
        print(f"{subscribed.number:>9,} domains  status {subscribed.status}  {subscribed.address}")
```

| `status` | Meaning |
|---|---|
| `0` | Not downloaded yet. |
| `1` | Downloaded. |
| `2` | Unchanged since the last download. |
| `3` | Unavailable at the last download: an older copy is in use. |
| `4` | Unavailable, with no copy: its domains aren't in effect. |

## Stricter rules for some devices

To block more for some devices, such as a child's tablet, put them in a group of their own, and give the group its own rules:

<!-- docs_src/blocking/groups.py -->
```python
import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    kids = api.groups.add("Kids", comment="Stricter rules").groups[0]

    # Group 0 is Default: the tablet keeps the usual blocking too.
    api.clients.add("192.168.1.50", comment="Tablet", groups=[0, kids.id])

    api.domains.add("deny", "regex", r"(\.|^)videos\.example$", groups=[kids.id])
```

Every list, rule and client starts in the Default group, ID `0`. So without groups of your own, everything applies to everyone. A device that no client matches gets the Default group's lists and rules.

A client names a device by one of these, tried in this order:

1. An IP address, such as `192.168.1.50`, or a subnet, such as `192.168.1.0/24`.
2. A MAC address, such as `12:34:56:78:9a:bc`.
3. A hostname, such as `tablet.lan`.
4. The Pi-hole's network interface, such as `:eth0`.

`api.clients.suggestions()` lists the devices the Pi-hole has seen that aren't clients yet.

> [!NOTE]
> gravitywell refuses to delete the Default group, with an `ArgumentError`. Pi-hole would re-create it empty, so every list, rule and client in it would stop applying.

## Finding out why a domain is blocked

To see what decides a domain, call `api.insights.explain_domain()`:

<!-- docs_src/blocking/explain.py -->
```python
import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    why = api.insights.explain_domain("ads.example.com")
    print(f"Blocking is {why.blocking}")
    for rule in why.rules:
        groups = ", ".join(why.groups[group] for group in rule.groups)
        print(f"{rule.type} rule ({rule.kind}) {rule.domain}, for {groups}")
    for match in why.lists:
        print(f"On the {match.type}list {match.address}")
    for query in why.recent_queries:
        print(query.time, query.client.ip, query.status)
```

In one call, it returns:

- Whether blocking is on, and the clients and groups with a status of their own.
- The clients that can reach the domain [for a while](#allowing-a-domain-for-a-while).
- The rules and list entries that match the domain, and their groups' names.
- The domain's recent queries, with what the Pi-hole did with each.

A query's `status` says what the Pi-hole did. [What each status means](statistics.md#what-each-status-means) lists them all.

- **`GRAVITY`:** blocked by a blocklist.
- **`DENYLIST` or `REGEX`:** blocked by an exact or a regex deny rule.
- **`FORWARDED` or `CACHE`:** answered, from upstream or from the cache.

For a device rather than a domain, `api.insights.explain_client()` returns the clients that match an IP address, their groups and its recent queries. Its `overrides` hold any blocking status set for that device, with the one in effect first. To search the rules and lists without the rest, use `api.search.lists()`.
