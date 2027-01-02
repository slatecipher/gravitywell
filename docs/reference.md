# API reference

Every public name in gravitywell, and each method on a client: the Pi-hole endpoint it calls, what it returns, and how its AI tool is marked. Each method's docstring has the details, such as its arguments, limits and errors.

| Name | What it is |
|---|---|
| [`PiHole`, `AsyncPiHole`](#clients) | The sync and async clients. |
| [`PiHoleAuth`](#clients) | The login, for a client's `auth=`. |
| [`replicate`, `areplicate`](#two-pi-holes) | Copy a primary's rules, lists and settings to a secondary. |
| [`combine_stats`, `acombine_stats`](#two-pi-holes) | Combine several Pi-holes' statistics. |
| [`PIHOLE_VERSIONS`, `__version__`](#versions) | The Pi-hole release gravitywell was modeled on, and gravitywell's own version. |
| [`gravitywell.models`](#models) | The models of request and response bodies. |
| [`gravitywell.config`](#saved-pi-holes) | `load_config()`, `load_env()` and the Pi-holes they load. |
| [`gravitywell.tls`](#https-certificates) | Trusting a Pi-hole's own HTTPS certificate. |
| [`gravitywell.mcp`](#mcp-server) | The MCP server, with the `mcp` extra. |
| [`gravitywell`](#command-line) | The command line. |

## Clients

```py
PiHole(base_url, *, auth, verify=True, transport=None)
AsyncPiHole(base_url, *, auth, verify=True, transport=None)
```

`PiHole` is an `httpx2.Client`, and `AsyncPiHole` an `httpx2.AsyncClient`, with the same methods as `async def`. See [Connecting to a Pi-hole](connecting.md) and [Async clients](async.md).

| Argument | What it is |
|---|---|
| `base_url` | The Pi-hole's URL, such as `http://pi.hole`. The client sets its path to `/api`. |
| `auth` | A `PiHoleAuth`. |
| `verify` | `True`, `False` to skip the check, or an `ssl.SSLContext`, such as from `gravitywell.tls`. |
| `transport` | An `httpx2` transport in place of the network, for tests. |

Close a client to log out: leave its `with` block, or call `close()`, or `await aclose()`.

<!-- api: gravitywell.PiHoleAuth -->

```py
PiHoleAuth(password: str | Callable[[], str])
```

Log in to a Pi-hole with a password, and send its session on requests.

Pass it as a client's `auth=`:

    with PiHole("http://pi.hole", auth=PiHoleAuth(password)) as api:
        api.info.version()

It logs in before the first request (`POST /api/auth`), sends the session in
the `X-FTL-SID` header, and logs in again once if a request gets a 401.
Concurrent requests share one login, since a Pi-hole allows only a few
sessions at a time. A failed login raises `clientx.StatusError`, an
`httpx2.HTTPStatusError`, with the login's response, as a failed request
does. Its `body` is a `SessionResponse` for a wrong password, whose
`session.message` says so, and an `ErrorResponse` for other errors, such
as too many logins. The clients log out when they close.

Use an application password, which Pi-hole's settings create. Two-factor
authentication isn't supported. To read the password at each login, such
as from a secret file that's replaced when it changes, pass a function
that returns it: `PiHoleAuth(lambda: path.read_text().strip())`. Async
clients call it in the event loop, so it should be quick.

<!-- /api -->

## Two Pi-holes

See [Copying a primary to a secondary](connecting.md#copying-a-primary-to-a-secondary). `areplicate` takes `AsyncPiHole` clients, and is otherwise the same. Neither is an AI tool.

<!-- api: gravitywell.replicate -->

```py
replicate(
    primary: PiHole,
    secondary: PiHole,
    *,
    update_gravity: bool = True,
) -> ReplicationReport
```

Copy the primary Pi-hole's rules, lists and settings to the secondary.

It copies them once, as they are when it runs: the secondary doesn't follow
later changes, so call it again after them. It restores the primary's
groups, lists, domain rules and clients onto the secondary, replacing its
own, from a Teleporter backup that never leaves memory. It updates the
secondary's gravity, so the lists' domains take effect, then copies the
primary's `dns`, `resolver` and `database` settings, such as local DNS
records and upstreams, in one change. The secondary keeps its passwords, web
server, DHCP and NTP settings, the settings of its own machine
(`dns.interface`, `dns.listeningMode`, `dns.port`, `dns.reply` and
`dns.hostRecord`), whether it's blocking (`dns.blocking.active`), and
those an environment variable sets on it.

It never changes the primary, and reads both Pi-holes before it changes
the secondary, so a failed read leaves the secondary as it was. The
restore restarts the secondary's FTL, which it waits for, and a settings
change may restart it again: each pauses its DNS for a few seconds. With
application passwords, both Pi-holes need `webserver.api.app_sudo` on: the
backup and the restore answer 403 without it.

| Argument | Description |
|---|---|
| `primary` | The Pi-hole to copy from. It's only read. |
| `secondary` | The Pi-hole to copy to. |
| `update_gravity` | Whether to update the secondary's gravity after restoring the lists, which takes seconds to minutes. Without it, a list the secondary didn't have blocks nothing until its next update. |

Returns the tables restored, the settings changed and skipped, and the gravity
update.

| Error | Raised |
|---|---|
| `clientx.StatusError` | If a Pi-hole answers with an error, its `body` an `ErrorResponse`. A failure after the restore leaves the secondary's gravity tables replaced. |
| `TimeoutError` | If the secondary doesn't restart within a minute of the restore. |

<!-- /api -->

See [Combining two Pi-holes' statistics](statistics.md#combining-two-pi-holes-statistics). `acombine_stats` takes `AsyncPiHole` clients, and is otherwise the same.

<!-- api: gravitywell.combine_stats -->

```py
combine_stats(*apis: PiHole) -> CombinedStats
```

Combine several Pi-holes' statistics of the last 24 hours as one's.

It adds up the queries, their history slot by slot, and their rates, and
works out the share blocked from the sums. It counts active clients by IP
address across the Pi-holes, so a device that uses both counts once, and
keeps what doesn't add up for each Pi-hole: its summary, blocking status,
messages, updates and FTL uptime. A Pi-hole that doesn't answer is left out,
and listed in `failed`; each takes 7 requests.

| Argument | Description |
|---|---|
| `*apis` | The Pi-holes, at least one. They're only read. |

Returns the combined statistics, and each Pi-hole's own.

| Error | Raised |
|---|---|
| `httpx2.HTTPError` | The first Pi-hole's error, if none answered. |
| `ValueError` | If no Pi-hole is given. |

<!-- /api -->

## Versions

| Name | What it is |
|---|---|
| `PIHOLE_VERSIONS` | The Pi-hole release gravitywell was modeled on and tested against, by component, such as `{"core": "v6.7", "web": "v6.6.2", "ftl": "v6.9.1"}`. See [Pi-hole compatibility](compatibility.md). |
| `__version__` | gravitywell's version, such as `0.9.0`. |

## Models

`gravitywell.models` holds the Pydantic models of request and response bodies, such as `SummaryResponse` and `TimeRange`. Import each from there.

Each method returns a model of the whole response body. Each response model has `took`, the seconds the Pi-hole spent.

## Saved Pi-holes

From `gravitywell.config`. See [Saving your Pi-holes](connecting.md#saving-your-pi-holes) and [Using environment variables](connecting.md#using-environment-variables).

<!-- api: gravitywell.config.load_config -->

```py
load_config(*, directory: Path | None = None) -> PiHoleConfigs
```

Load the saved Pi-holes: the primary, and the secondary if there is one.

It reads each Pi-hole's URL and certificate check from `config.toml`, and
its password from the section of the same name in `credentials.toml`, in
`directory`, or else in `$GRAVITYWELL_CONFIG_DIR`,
`$XDG_CONFIG_HOME/gravitywell` or `~/.config/gravitywell`, the first set.
It reads only those files: `PIHOLE_URL` and `PIHOLE_PASSWORD` in the
environment don't count, as they're for `load_env()`. The secondary is
`None` only when `config.toml` has no `[secondary]` section: one with a
wrong value raises, rather than being skipped.

| Argument | Description |
|---|---|
| `directory` | The folder of the saved files, in place of the default. |

| Error | Raised |
|---|---|
| `FileNotFoundError` | If `config.toml`, `credentials.toml` or a CA file is missing. |
| `ValueError` | If `config.toml` or `credentials.toml` isn't valid TOML, `config.toml` has no `[primary]` section or has a wrong value, a Pi-hole has no password, or a CA file holds no certificate. A Pi-hole's section has `verify` or `key_pin`, not both. |

<!-- /api -->

<!-- api: gravitywell.config.load_env -->

```py
load_env(*, env_file: Path | str | None = None) -> PiHoleConfigs
```

Load the Pi-holes the environment names, as `gravitywell --env` does.

The primary comes from `PIHOLE_URL` and `PIHOLE_PASSWORD`, with
`PIHOLE_KEY_PIN` or `PIHOLE_VERIFY` for its HTTPS certificate. The
secondary comes from the same variables with `PIHOLE_SECONDARY_`, and is
`None` only when none of those has a value: one half set raises, rather
than being skipped. An empty variable counts as not set, but a password
may be empty, for a Pi-hole without one. It never reads the saved files.

| Argument | Description |
|---|---|
| `env_file` | A `.env` file to read the variables from too. Those already set win over the file's, whose values are read as written, without `${...}` expansion. The environment stays as it was. |

| Error | Raised |
|---|---|
| `FileNotFoundError` | If `env_file` or a CA file is missing. |
| `ValueError` | If a variable is missing or wrong, naming it, or a CA file holds no certificate. |

<!-- /api -->

<!-- api: gravitywell.config.PiHoleConfigs -->

```py
PiHoleConfigs(primary: PiHoleConfig, secondary: PiHoleConfig | None)
```

The Pi-holes `load_config()` or `load_env()` loads.

Iterating over it yields the primary, then the secondary if there is one.

| Attribute | Description |
|---|---|
| `primary` | The primary Pi-hole. |
| `secondary` | The secondary Pi-hole, or `None` if there is none. |

<!-- /api -->

<!-- api: gravitywell.config.PiHoleConfig -->

```py
PiHoleConfig(url: str, password: str, verify: ssl.SSLContext | bool)
```

A Pi-hole from the saved files or the environment, ready to connect to.

| Attribute | Description |
|---|---|
| `url` | The Pi-hole's URL, such as `http://pi.hole`. |
| `password` | Its application password, left out of the `repr`. |
| `verify` | How to check its HTTPS certificate, for a client's `verify=`: `True`, `False`, or an `ssl.SSLContext` that trusts the key pin or the CA file given for it. |

<!-- /api -->

`PiHoleName` is `Literal["primary", "secondary"]`.

## HTTPS certificates

From `gravitywell.tls`. See [Connecting over HTTPS](connecting.md#connecting-over-https).

<!-- api: gravitywell.tls.pihole_key -->

```py
pihole_key(pin: str) -> ssl.SSLContext
```

Trust the Pi-hole whose certificate has this public key, and no other.

The pin is the SHA-256 of the certificate's public key, in base64, as
`gravitywell trust HOST` prints it (`sha256/` before it, and hex, work
too). A new certificate for the same key keeps working; a new key fails
with `ssl.SSLCertVerificationError`, before the request, and so the
password, is sent.

The certificate a Pi-hole makes itself gets a new key each time it's
renewed, every 45 days by default. To keep one key, set the Pi-hole's
`webserver.tls.validity` to `0` and make a certificate once, with
`sudo pihole-FTL --gen-x509 /etc/pihole/tls.pem`: it's valid for about 30
years, and never renewed.

The certificate's chain, name and dates aren't checked: the key is. A
Pi-hole is often reached by an address its certificate doesn't name.

| Error | Raised |
|---|---|
| `ValueError` | If `pin` isn't a SHA-256 digest. |

<!-- /api -->

<!-- api: gravitywell.tls.pihole_certificate -->

```py
pihole_certificate(certificate: str | bytes | PathLike[str]) -> ssl.SSLContext
```

Trust this certificate, or the authority that signed it, until replaced.

`certificate` is the PEM text, or a path to a PEM file: the Pi-hole's own
certificate, or its authority, `/etc/pihole/tls_ca.crt` on the Pi-hole.
The name isn't checked, as a Pi-hole is often reached by an address its
certificate doesn't name, and Python 3.13's strict checks are relaxed, as
the authority a Pi-hole makes lacks the key usage extension they require.
The certificate a Pi-hole makes itself, and its authority, are replaced
every 45 days by default: `pihole_key` explains how to keep one.

<!-- /api -->

<!-- api: gravitywell.tls.key_pin -->

```py
key_pin(der: bytes) -> str
```

Return the pin of a DER certificate's public key: its SHA-256, in base64.

That's the SubjectPublicKeyInfo's digest, as `curl --pinnedpubkey` and
`openssl pkey -pubin -outform DER | openssl dgst -sha256 -binary | base64`
compute it.

| Error | Raised |
|---|---|
| `ValueError` | If `der` isn't a certificate, or its key is of a kind `cryptography` can't read. |

<!-- /api -->

## MCP server

From `gravitywell.mcp`, with the `mcp` extra. See [Building your own server](mcp.md#building-your-own-server).

<!-- api: gravitywell.mcp.create_server -->

```py
create_server(
    api: AsyncPiHole,
    *,
    secondary: AsyncPiHole | None = None,
    areas: Collection[str] | None = None,
    access: Access = Access.READ,
) -> FastMCP
```

Build an MCP server with `api`'s AI tools.

It registers the tools of the areas named, or of every area, that `access`
allows. With a `secondary`, it also registers `insights_combined_stats`, in
the `insights` area, which combines both Pi-holes' statistics, and with
`Access.DESTRUCTIVE`, `dns_set_blocking_on_both`, in the `dns` area, which
turns blocking on or off on both, and `replicate_to_secondary`, in the
`replicate` area, which copies `api`'s rules, lists and DNS settings to
the secondary when called. The server closes the clients, logging out,
when it stops.

| Argument | Description |
|---|---|
| `api` | The client the tools call the Pi-hole through: the primary, when there's a secondary. |
| `secondary` | A client for a secondary Pi-hole, to combine statistics with, change blocking on, and replicate `api` onto. |
| `areas` | API areas, such as `stats` and `queries`: the first part of a tool's name, and its tag. Every area by default. |
| `access` | What the tools may do: the read-only tools by default. Its value, such as `"write"`, works too. |

| Error | Raised |
|---|---|
| `ValueError` | If an area isn't one of gravitywell's, or `access` isn't an access level. |

<!-- /api -->

`Access`, the access levels:

<!-- api: gravitywell.mcp.Access -->

What the tools may do, from the least allowed to the most.

Each level includes the ones before it. As a `StrEnum`, each is its value,
as `gravitywell mcp --access` takes it: `Access("write")` is `Access.WRITE`.

| Attribute | Description |
|---|---|
| `READ` | The read-only tools, which change nothing. |
| `WRITE` | Also those that change something without deleting or overwriting anything, such as adding a domain rule. |
| `DESTRUCTIVE` | Every tool, including those that delete, flush, overwrite or restart, and with a secondary, `dns_set_blocking_on_both` and `replicate_to_secondary`. |

<!-- /api -->

## Command line

`gravitywell`, also `python -m gravitywell`, is in the core package. `mcp` needs the `mcp` extra.

```text
gravitywell [--config DIR | --env | --env-file FILE] COMMAND
```

The options before the command choose the Pi-holes for every command: the saved ones, or the one the environment names. See [Command options](mcp.md#command-options).

| Command | What it does |
|---|---|
| `setup [--pihole primary\|secondary]` | Asks for the Pi-holes, logs in to check them, and saves them. With Pi-holes saved, each question offers the saved answer. `--pihole` updates one. See [Saving your Pi-holes](connecting.md#saving-your-pi-holes). |
| `trust [HOST] [--port PORT] [--save primary\|secondary]` | Prints a Pi-hole's certificate and the pin of its key, sending nothing. `--save` pins a saved Pi-hole at its saved URL. See [Pinning its key](connecting.md#pinning-its-key). |
| `replicate [--no-gravity]` | Copies the saved primary to the saved secondary, once, and prints what it copied. See [Serving two Pi-holes](mcp.md#serving-two-pi-holes). |
| `mcp [--pihole …] [--access …] [--areas LIST] [--http [HOST][:PORT]]` | Serves the AI tools over MCP. See [MCP server](mcp.md). |

## Reading the method tables

Each area below lists its methods, in a table of three columns:

- **Method:** the call on a client named `api`, with its defaults, what it returns, and its docstring's summary. `…` stands for more optional arguments. `AsyncPiHole` has the same method, to `await`.
- **Pi-hole endpoint:** the request it sends, under `/api`. A method that checks first, such as deleting a local DNS record, sends a `GET` before it.
- **AI tool:** how [`list_tools`](ai-tools.md) marks its tool, which decides whether [`gravitywell mcp`](mcp.md#choosing-what-the-tools-may-do) serves it:
  - **read-only:** changes nothing. Served by default.
  - **write:** adds, and deletes or overwrites nothing. Served with `--access write`.
  - **destructive:** deletes, overwrites, restarts or flushes. Served with `--access destructive`.
  - **not a tool:** for Python code only.

## Insights: `api.insights`

Methods that answer in one call what takes several endpoints. See [Insights tools](ai-tools.md#insights-tools).

| Method | Pi-hole endpoints | AI tool |
|---|---|---|
| `api.insights.explain_domain(domain, recent=10)` → `DomainExplanation`<br>Explain what the Pi-hole does with a domain, and why, in one call. | `GET /api/dns/blocking`<br>`GET /api/search/{domain}`<br>`GET /api/groups`<br>`GET /api/queries` | read-only |
| `api.insights.explain_client(address, recent=10)` → `ClientExplanation`<br>Explain who a client is, which groups it's in, and what it asked for. | `GET /api/dns/blocking`<br>`GET /api/network/devices`<br>`GET /api/clients`<br>`GET /api/groups`<br>`GET /api/queries` | read-only |
| `api.insights.check_health()` → `HealthReport`<br>Check the Pi-hole's health in one call, and list what's wrong. | `GET /api/dns/blocking`<br>`GET /api/info/messages`<br>`GET /api/info/version`<br>`GET /api/lists`<br>`GET /api/padd` | read-only |

## Blocking: `api.dns`

Whether the Pi-hole is blocking, and switching it. See [Pausing blocking](blocking.md#pausing-blocking).

| Method | Pi-hole endpoint | AI tool |
|---|---|---|
| `api.dns.blocking()` → `BlockingResponse`<br>Fetch whether the Pi-hole is blocking ads and trackers right now. | `GET /api/dns/blocking` | read-only |
| `api.dns.set_blocking(blocking, timer=None, client=None, group=None)` → `BlockingResponse`<br>Turn blocking of ads and trackers on or off, for all or for some. | `POST /api/dns/blocking` | destructive |
| `api.dns.reset_blocking(client=None, group=None)` → `BlockingResponse`<br>Make a client or group follow the Pi-hole's own blocking again. | `POST /api/dns/blocking` | destructive |
| `api.dns.allow_domain(domain, client, timer)` → `BlockingResponse`<br>Let one client reach one blocked domain for a while. | `POST /api/dns/blocking` | destructive |
| `api.dns.cancel_allowed_domain(domain, client)` → `BlockingResponse`<br>Stop letting one client reach a domain, before its timer ends. | `POST /api/dns/blocking` | destructive |

## Domain rules: `api.domains`

Allow and deny rules for single domains (`exact`) or patterns (`regex`). See [Blocking or allowing a domain](blocking.md#blocking-or-allowing-a-domain).

| Method | Pi-hole endpoint | AI tool |
|---|---|---|
| `api.domains.list()` → `DomainsResponse`<br>Fetch all of the Pi-hole's allow and deny rules for domains. | `GET /api/domains` | read-only |
| `api.domains.get(rule_type, rule_kind, domain)` → `DomainsResponse`<br>Fetch one allow or deny rule. | `GET /api/domains/{rule_type}/{rule_kind}/{domain}` | read-only |
| `api.domains.add(rule_type, rule_kind, domain, comment=None, groups=None, enabled=True)` → `ChangedDomainsResponse`<br>Add allow or deny rules for one or more domains. | `POST /api/domains/{rule_type}/{rule_kind}` | write |
| `api.domains.update(rule_type, rule_kind, domain, comment=None, groups=None, enabled=True)` → `ChangedDomainsResponse`<br>Change an allow or deny rule's comment, groups or state. | `PUT /api/domains/{rule_type}/{rule_kind}/{domain}` | destructive |
| `api.domains.move(domain, from_type, from_kind, to_type, to_kind, comment=None, …)` → `ChangedDomainsResponse`<br>Move an allow or deny rule to another type or kind. | `PUT /api/domains/{to_type}/{to_kind}/{domain}` | destructive |
| `api.domains.delete(rule_type, rule_kind, domain)` → `None`<br>Delete an allow or deny rule. | `DELETE /api/domains/{rule_type}/{rule_kind}/{domain}` | destructive |
| `api.domains.batch.delete(rules)` → `None`<br>Delete several allow or deny rules at once. | `POST /api/domains:batchDelete` | destructive |

## Blocklists and allowlists: `api.lists`

The blocklists and allowlists the Pi-hole subscribes to. See [Subscribing to a list](blocking.md#subscribing-to-a-list).

| Method | Pi-hole endpoint | AI tool |
|---|---|---|
| `api.lists.list(list_type=None)` → `ListsResponse`<br>Fetch the blocklists and allowlists the Pi-hole subscribes to. | `GET /api/lists` | read-only |
| `api.lists.get(address, list_type=None)` → `ListsResponse`<br>Fetch one subscribed list by its URL. | `GET /api/lists/{address}` | read-only |
| `api.lists.add(list_type, address, comment=None, groups=None, enabled=True)` → `ChangedListsResponse`<br>Subscribe the Pi-hole to one or more blocklists or allowlists. | `POST /api/lists` | write |
| `api.lists.update(address, list_type, comment=None, groups=None, enabled=True)` → `ChangedListsResponse`<br>Change a subscribed list's comment, groups or state. | `PUT /api/lists/{address}` | destructive |
| `api.lists.delete(address, list_type)` → `None`<br>Unsubscribe the Pi-hole from a list. | `DELETE /api/lists/{address}` | destructive |
| `api.lists.batch.delete(lists)` → `None`<br>Unsubscribe the Pi-hole from several lists at once. | `POST /api/lists:batchDelete` | destructive |

## Groups: `api.groups`

Groups of clients, which rules and lists apply to. The Default group has ID `0`. See [Stricter rules for some devices](blocking.md#stricter-rules-for-some-devices).

| Method | Pi-hole endpoint | AI tool |
|---|---|---|
| `api.groups.list()` → `GroupsResponse`<br>Fetch the Pi-hole's groups of clients. | `GET /api/groups` | read-only |
| `api.groups.get(name)` → `GroupsResponse`<br>Fetch one group by its name. | `GET /api/groups/{name}` | read-only |
| `api.groups.add(name, comment=None, enabled=True)` → `ChangedGroupsResponse`<br>Add one or more groups. | `POST /api/groups` | write |
| `api.groups.update(name, comment=None, enabled=True)` → `ChangedGroupsResponse`<br>Change a group's comment or state. | `PUT /api/groups/{name}` | destructive |
| `api.groups.rename(name, new_name, comment=None, enabled=True)` → `ChangedGroupsResponse`<br>Rename a group. | `PUT /api/groups/{name}` | destructive |
| `api.groups.delete(name)` → `None`<br>Delete a group. | `DELETE /api/groups/{name}` | destructive |
| `api.groups.batch.delete(groups)` → `None`<br>Delete several groups at once. | `POST /api/groups:batchDelete` | destructive |

## Clients: `api.clients`

The devices the Pi-hole recognizes by IP address, subnet, MAC address, hostname or interface, and their groups. See [Stricter rules for some devices](blocking.md#stricter-rules-for-some-devices).

| Method | Pi-hole endpoint | AI tool |
|---|---|---|
| `api.clients.list()` → `ClientsResponse`<br>Fetch the clients the Pi-hole recognizes, with their groups. | `GET /api/clients` | read-only |
| `api.clients.get(client)` → `ClientsResponse`<br>Fetch one client by its identifier. | `GET /api/clients/{client}` | read-only |
| `api.clients.suggestions(count=50)` → `ClientSuggestionsResponse`<br>Fetch devices the Pi-hole has seen that aren't configured clients. | `GET /api/clients/_suggestions` | read-only |
| `api.clients.add(client, comment=None, groups=None)` → `ChangedClientsResponse`<br>Add one or more clients, to put devices into groups. | `POST /api/clients` | write |
| `api.clients.update(client, comment=None, groups=None)` → `ChangedClientsResponse`<br>Change a client's comment or groups. | `PUT /api/clients/{client}` | destructive |
| `api.clients.delete(client)` → `None`<br>Delete a client. | `DELETE /api/clients/{client}` | destructive |
| `api.clients.batch.delete(clients)` → `None`<br>Delete several clients at once. | `POST /api/clients:batchDelete` | destructive |

## Search: `api.search`

The rules and list entries that match a domain. See [Finding out why a domain is blocked](blocking.md#finding-out-why-a-domain-is-blocked).

| Method | Pi-hole endpoint | AI tool |
|---|---|---|
| `api.search.lists(domain, partial=False, count=20)` → `SearchResponse`<br>Find the allow/deny rules and list entries that match a domain. | `GET /api/search/{domain}` | read-only |

## Statistics: `api.stats`

Totals and top lists over the last 24 hours, and, under `database`, over a time range. See [Statistics and the query log](statistics.md).

| Method | Pi-hole endpoint | AI tool |
|---|---|---|
| `api.stats.summary()` → `SummaryResponse`<br>Fetch totals of the Pi-hole's queries, clients and blocklists. | `GET /api/stats/summary` | read-only |
| `api.stats.top_domains(blocked=False, count=10)` → `TopDomainsResponse`<br>Fetch the most queried domains, permitted or blocked. | `GET /api/stats/top_domains` | read-only |
| `api.stats.top_clients(blocked=False, count=10)` → `TopClientsResponse`<br>Fetch the clients that sent the Pi-hole the most queries. | `GET /api/stats/top_clients` | read-only |
| `api.stats.upstreams()` → `UpstreamsResponse`<br>Fetch the Pi-hole's upstream DNS servers, with counts and speeds. | `GET /api/stats/upstreams` | read-only |
| `api.stats.query_types()` → `QueryTypesResponse`<br>Fetch how many queries of each DNS record type the Pi-hole got. | `GET /api/stats/query_types` | read-only |
| `api.stats.recent_blocked(count=1)` → `RecentBlockedResponse`<br>Fetch the domains the Pi-hole blocked most recently. | `GET /api/stats/recent_blocked` | read-only |
| `api.stats.database.summary(time_range)` → `DatabaseSummaryResponse`<br>Fetch totals of the Pi-hole's queries over a time range. | `GET /api/stats/database/summary` | read-only |
| `api.stats.database.top_domains(time_range, blocked=False, count=10)` → `DatabaseTopDomainsResponse`<br>Fetch the most queried domains over a time range. | `GET /api/stats/database/top_domains` | read-only |
| `api.stats.database.top_clients(time_range, blocked=False, count=10)` → `DatabaseTopClientsResponse`<br>Fetch the clients that sent the most queries over a time range. | `GET /api/stats/database/top_clients` | read-only |
| `api.stats.database.upstreams(time_range)` → `DatabaseUpstreamsResponse`<br>Fetch where the Pi-hole's queries went over a time range. | `GET /api/stats/database/upstreams` | read-only |
| `api.stats.database.query_types(time_range)` → `QueryTypesResponse`<br>Fetch the Pi-hole's queries by DNS record type over a time range. | `GET /api/stats/database/query_types` | read-only |

## Activity history: `api.history`

Query counts in 10-minute slots, over the last 24 hours or, under `database`, a time range. See [Seeing activity over time](statistics.md#seeing-activity-over-time).

| Method | Pi-hole endpoint | AI tool |
|---|---|---|
| `api.history.activity()` → `ActivityResponse`<br>Fetch the Pi-hole's query counts over the last 24 hours. | `GET /api/history` | read-only |
| `api.history.clients(count=None)` → `ClientActivityResponse`<br>Fetch each client's query counts over the last 24 hours. | `GET /api/history/clients` | read-only |
| `api.history.database.activity(time_range)` → `DatabaseActivityResponse`<br>Fetch the Pi-hole's query counts over a time range. | `GET /api/history/database` | read-only |
| `api.history.database.clients(time_range)` → `DatabaseClientActivityResponse`<br>Fetch each client's query counts over a time range. | `GET /api/history/database/clients` | read-only |

## Query log: `api.queries`

The query log, one entry per DNS query. See [Searching the query log](statistics.md#searching-the-query-log).

| Method | Pi-hole endpoint | AI tool |
|---|---|---|
| `api.queries.log(time_range=None, domain=None, client_ip=None, client_name=None, …)` → `QueryLogResponse`<br>Fetch DNS queries from the Pi-hole's query log, newest first. | `GET /api/queries` | read-only |
| `api.queries.suggestions(count=30)` → `QuerySuggestionsResponse`<br>Fetch values to filter the query log by. | `GET /api/queries/suggestions` | read-only |

## Settings: `api.config`

Local DNS and CNAME records, upstream servers, reverse servers, static DHCP leases, and the other settings gravitywell covers. Changes need `app_sudo` with an application password. See [Settings](settings.md).

| Method | Pi-hole endpoint | AI tool |
|---|---|---|
| `api.config.dns_records()` → `DnsRecordsResponse`<br>List the local DNS records: hostnames the Pi-hole answers itself. | `GET /api/config/dns/hosts` | read-only |
| `api.config.add_dns_record(ip, hostname)` → `None`<br>Add a local DNS record, so the Pi-hole answers `hostname` with `ip`. | `PUT /api/config/dns/hosts/{entry}` | write |
| `api.config.delete_dns_record(ip, hostname)` → `None`<br>Delete a local DNS record, so the Pi-hole stops answering `hostname`. | `DELETE /api/config/dns/hosts/{entry}` | destructive |
| `api.config.cname_records()` → `CnameRecordsResponse`<br>List the local CNAME records: aliases the Pi-hole answers itself. | `GET /api/config/dns/cnameRecords` | read-only |
| `api.config.add_cname_record(domain, target, ttl=None)` → `None`<br>Add a local CNAME record, making `domain` an alias of `target`. | `PUT /api/config/dns/cnameRecords/{entry}` | write |
| `api.config.delete_cname_record(domain, target)` → `None`<br>Delete a local CNAME record, so `domain` is no longer an alias. | `DELETE /api/config/dns/cnameRecords/{entry}` | destructive |
| `api.config.upstreams()` → `UpstreamServersResponse`<br>List the upstream DNS servers the Pi-hole forwards queries to. | `GET /api/config/dns/upstreams` | read-only |
| `api.config.set_upstreams(servers, etag=None)` → `UpstreamServersResponse`<br>Replace the upstream DNS servers the Pi-hole forwards queries to. | `PATCH /api/config/dns/upstreams` | destructive |
| `api.config.settings(key)` → `ConfigSettingsResponse`<br>Read Pi-hole settings, with Pi-hole's own description of each. | `GET /api/config/{key}?detailed=true` | read-only |
| `api.config.update(changes, etag=None)` → `ChangedSettingsResponse`<br>Change one or more Pi-hole settings at once, all or none. | `PATCH /api/config`<br>`PATCH /api/config/{key}?detailed=true`, with an `etag` | destructive |
| `api.config.update_unchecked(changes)` → `ChangedSettingsResponse`<br>Change one or more Pi-hole settings at once, all or none, unchecked: `update()` without its checks, for code. | `PATCH /api/config` | not a tool |
| `api.config.reverse_servers()` → `ReverseServersResponse`<br>List the reverse servers, formerly called conditional forwarding. | `GET /api/config/dns/revServers` | read-only |
| `api.config.add_reverse_server(network, server, domain=None, enabled=True)` → `None`<br>Add a reverse server, formerly called conditional forwarding. | `PUT /api/config/dns/revServers/{entry}` | write |
| `api.config.delete_reverse_server(network, server)` → `None`<br>Delete a reverse server, formerly called conditional forwarding. | `DELETE /api/config/dns/revServers/{entry}` | destructive |
| `api.config.static_leases()` → `StaticLeasesResponse`<br>List the static DHCP leases: addresses a device always gets. | `GET /api/config/dhcp/hosts` | read-only |
| `api.config.add_static_lease(hwaddr, ip, hostname=None)` → `None`<br>Add a static DHCP lease, so a device always gets the same address. | `PUT /api/config/dhcp/hosts/{entry}` | write |
| `api.config.delete_static_lease(hwaddr)` → `None`<br>Delete a device's static DHCP lease. | `DELETE /api/config/dhcp/hosts/{entry}` | destructive |

## Clusters: `api.cluster`

The Pi-holes that keep each other's settings and lists the same. See [Clusters](clusters.md).

| Method | Pi-hole endpoint | AI tool |
|---|---|---|
| `api.cluster.status()` → `ClusterStatusResponse`<br>Fetch the state of the Pi-hole's cluster, and of each Pi-hole in it. | `GET /api/cluster/status` | read-only |
| `api.cluster.discover()` → `DiscoveredNodesResponse`<br>Find the clustered Pi-holes on the Pi-hole's own network. | `GET /api/cluster/discover` | read-only |
| `api.cluster.create(url)` → `None`<br>Start a cluster with this Pi-hole as its only member. | `GET /api/cluster/status`<br>`PATCH /api/config` | not a tool |
| `api.cluster.join(url, password, pin=None, totp=None, own_url=None)` → `None`<br>Join another Pi-hole's cluster, which replaces this one's settings. | `GET /api/cluster/status`<br>`POST /api/cluster/join` | not a tool |
| `api.cluster.leave()` → `LeaveClusterResponse`<br>Take this Pi-hole out of its cluster. | `POST /api/cluster/leave` | not a tool |

## DHCP: `api.dhcp`

The leases of the Pi-hole's DHCP server. See [Seeing the devices on your network](maintenance.md#seeing-the-devices-on-your-network).

| Method | Pi-hole endpoint | AI tool |
|---|---|---|
| `api.dhcp.leases()` → `DhcpLeasesResponse`<br>Fetch the IP addresses the Pi-hole's DHCP server has leased. | `GET /api/dhcp/leases` | read-only |
| `api.dhcp.delete_lease(ip)` → `None`<br>End a DHCP lease, freeing its IP address. | `DELETE /api/dhcp/leases/{ip}` | destructive |

## Network: `api.network`

The devices the Pi-hole has seen, and its machine's interfaces, routes and gateway. See [Seeing the devices on your network](maintenance.md#seeing-the-devices-on-your-network).

| Method | Pi-hole endpoint | AI tool |
|---|---|---|
| `api.network.devices(max_devices=10, max_addresses=3)` → `NetworkDevicesResponse`<br>Fetch the devices the Pi-hole has seen on the network. | `GET /api/network/devices` | read-only |
| `api.network.delete_device(device_id)` → `None`<br>Remove a device from the Pi-hole's network table. | `DELETE /api/network/devices/{device_id}` | destructive |
| `api.network.gateway()` → `GatewayResponse`<br>Fetch the Pi-hole machine's default routes and gateways. | `GET /api/network/gateway` | read-only |
| `api.network.interfaces()` → `InterfacesResponse`<br>Fetch the Pi-hole machine's network interfaces. | `GET /api/network/interfaces` | read-only |
| `api.network.routes()` → `RoutesResponse`<br>Fetch the Pi-hole machine's routes, from every routing table. | `GET /api/network/routes` | read-only |

## Pi-hole information: `api.info`

Versions, the machine's resources and sensors, FTL's state, and the diagnosis messages. See [Health and maintenance](maintenance.md).

| Method | Pi-hole endpoint | AI tool |
|---|---|---|
| `api.info.messages()` → `MessagesResponse`<br>Fetch the problems the Pi-hole reports on its diagnosis page. | `GET /api/info/messages` | read-only |
| `api.info.message_count()` → `MessageCountResponse`<br>Fetch how many problems the Pi-hole reports. | `GET /api/info/messages/count` | read-only |
| `api.info.delete_messages(ids)` → `None`<br>Delete diagnosis messages, such as ones whose problem is fixed. | `DELETE /api/info/messages/{ids}` | destructive |
| `api.info.system()` → `SystemInfoResponse`<br>Fetch the Pi-hole machine's uptime, memory, processes and CPU use. | `GET /api/info/system` | read-only |
| `api.info.host()` → `HostInfoResponse`<br>Fetch the Pi-hole machine's operating system and hardware model. | `GET /api/info/host` | read-only |
| `api.info.sensors()` → `SensorsResponse`<br>Fetch the Pi-hole machine's hardware sensors and CPU temperature. | `GET /api/info/sensors` | read-only |
| `api.info.ftl()` → `FtlInfoResponse`<br>Fetch FTL's database contents, privacy level and resource use. | `GET /api/info/ftl` | read-only |
| `api.info.database()` → `DatabaseInfoResponse`<br>Fetch the query database's size and how many queries it holds. | `GET /api/info/database` | read-only |
| `api.info.metrics()` → `MetricsResponse`<br>Fetch FTL's DNS cache and reply counters, and its DHCP counters. | `GET /api/info/metrics` | read-only |
| `api.info.version()` → `VersionResponse`<br>Fetch the installed versions of the Pi-hole's components. | `GET /api/info/version` | read-only |

## PADD summary: `api.padd`

The Pi-hole's state in one call, as the PADD dashboard shows it. See [Taking a quick look](maintenance.md#taking-a-quick-look).

| Method | Pi-hole endpoint | AI tool |
|---|---|---|
| `api.padd.summary(full=False)` → `PaddResponse`<br>Fetch a summary of the Pi-hole's state in one call, as PADD shows it. | `GET /api/padd` | read-only |

## Logs: `api.logs`

The newest lines of the DNS resolver's, FTL's and the web server's logs, with session IDs, CSRF tokens and password hashes redacted. See [Following a log](maintenance.md#following-a-log).

| Method | Pi-hole endpoint | AI tool |
|---|---|---|
| `api.logs.dnsmasq(next_id=None, lines=None)` → `LogResponse`<br>Fetch the newest lines of the DNS resolver's log, dnsmasq's. | `GET /api/logs/dnsmasq` | read-only |
| `api.logs.ftl(next_id=None, lines=None)` → `LogResponse`<br>Fetch the newest lines of FTL's log, Pi-hole's own. | `GET /api/logs/ftl` | read-only |
| `api.logs.webserver(next_id=None, lines=None)` → `LogResponse`<br>Fetch the newest lines of the web server's log. | `GET /api/logs/webserver` | read-only |

## Actions: `api.action`

Gravity updates, restarting FTL, and flushing the query log or the network table. See [Running maintenance actions](maintenance.md#running-maintenance-actions).

| Method | Pi-hole endpoint | AI tool |
|---|---|---|
| `api.action.update_gravity()` → `GravityUpdate`<br>Update gravity, downloading the lists and rebuilding their domains. | `POST /api/action/gravity` | destructive |
| `api.action.restart_dns()` → `None`<br>Restart FTL, the Pi-hole's DNS server, web server and API. | `POST /api/action/restartdns` | destructive |
| `api.action.flush_logs()` → `None`<br>Delete the last 24 hours of queries and the DNS resolver's log. | `POST /api/action/flush/logs` | destructive |
| `api.action.flush_network()` → `None`<br>Forget every device in the Pi-hole's network table. | `POST /api/action/flush/network` | destructive |

## Sessions: `api.sessions`

The sessions logged in to the API. Needs `app_sudo` with an application password. See [Ending sessions apps left open](maintenance.md#ending-sessions-apps-left-open).

| Method | Pi-hole endpoint | AI tool |
|---|---|---|
| `api.sessions.delete(session_id)` → `None`<br>Log out a session, by its number from the session list. | `DELETE /api/auth/session/{session_id}` | destructive |
| `api.sessions.list()` → `ActiveSessionsResponse`<br>List the sessions logged in to the Pi-hole's API. | `GET /api/auth/sessions` | read-only |

## Teleporter backups: `api.teleporter`

Teleporter backups, for Python code only: they hold password hashes, so they aren't AI tools. They need `app_sudo` with an application password. See [Backing up a Pi-hole](maintenance.md#backing-up-a-pi-hole).

| Method | Pi-hole endpoint | AI tool |
|---|---|---|
| `api.teleporter.export(password=None)` → `Iterator[bytes]`<br>Download a Teleporter backup of the Pi-hole, encrypted if asked. | `GET /api/teleporter`<br>`POST /api/teleporter/export` | not a tool |
| `api.teleporter.restore(archive, parts=None, password=None)` → `RestoreResponse`<br>Restore the Pi-hole from a Teleporter backup, replacing its contents. | `POST /api/teleporter` | not a tool |

