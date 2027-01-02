# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html). While the version is below 1.0, the public API may change between minor versions.

## [Unreleased]

### Added

- `api.dns.set_blocking()` takes a `client` or a `group`, to turn blocking on or off for only that one. `api.dns.reset_blocking()` ends it.
- `api.dns.allow_domain()` lets one client reach one blocked domain for a while, and `api.dns.cancel_allowed_domain()` ends it early.
- `BlockingResponse` has `overrides` and `allowances`, which list what's in effect. Their models are `BlockingOverride` and `DomainAllowance`.
- `api.insights.explain_client()` and `explain_domain()` say which clients and groups have a blocking status of their own, and which domains are allowed for a while. `explain_client()` also says whether blocking is on.
- `api.teleporter.export()` takes a `password`, and the Pi-hole encrypts the backup with it. `api.teleporter.restore()` takes it too.
- `api.config.settings()` and `upstreams()` return an `etag`. Pass it to `update()` or `set_upstreams()`, and the Pi-hole refuses the change, with a 412, if what it covers changed since.
- The MCP server's tool that turns blocking on or off everywhere takes a `client` or a `group`, to do it for only that one.
- gravitywell works with any number of Pi-holes, each with a name. `gravitywell setup` asks for as many as you have, and `config.toml` has a section for each.
- `PiHole` and `AsyncPiHole` take a `name=`, the host by default. `PiHoleConfig`, `PiHoleStats` and `PiHoleFailure` have a `name` too.
- `api.cluster` sets up and checks a cluster of Pi-holes, which keep each other's settings and lists the same: `create()`, `join()`, `leave()`, `status()` and `discover()`. The last two are AI tools, in the new `cluster` area.

### Changed

- **Breaking:** `load_config()` and `load_env()` return Pi-holes by name: `configs["primary"]` rather than `configs.primary`, and `"secondary" in configs` rather than `configs.secondary is None`. Files already saved keep working, with the names `primary` and `secondary`.
- **Breaking:** `create_server()` takes `others=`, a list of clients, in place of `secondary=`.
- **Breaking:** the MCP server's `dns_set_blocking_on_both` tool is now `dns_set_blocking_on_all`, and changes every Pi-hole. Its result names each one in `name`, rather than `pihole`. The model `BothBlocking` is now `CombinedBlocking`.
- **Breaking:** `gravitywell mcp --pihole` takes any saved Pi-hole's name, and serves that one alone. `--pihole primary` used to add the tools for both: leave the option out for those.
- `gravitywell setup --pihole` and `gravitywell trust --save` take any Pi-hole's name.
- `api.insights.check_health()` says when a timed pause leaves blocking on for some clients or groups.
- `api.config.update()` refuses `dns.upstreamCA`, a setting Pi-hole v7 adds: the Pi-hole accepts a path that doesn't exist, and then refuses every lookup that needs an encrypted upstream server. `update_unchecked()` still changes it.

### Removed

- **Breaking:** `PiHoleName`, from `gravitywell.config`, as a name can be any.
- **Breaking:** `replicate()`, `areplicate()` and `ReplicationReport`, the `gravitywell replicate` command, and the MCP server's `replicate_to_secondary` tool with its `replicate` area. To keep Pi-holes the same, put them in a cluster with `api.cluster`.

### Fixed

- `api.insights.explain_client()` lists the narrowest subnet first when several hold the client, as Pi-hole uses that one's groups. It kept the order the Pi-hole returned them in.
- `api.padd.summary(full=True)` works on a Pi-hole whose machine has no default route. The `name` of a `PaddInterface` is now `None` there, where it raised `pydantic.ValidationError`.
- The docs say what an invalid regex in a list does to `api.domains.add()`: the Pi-hole refuses the whole list, not only that regex.

## [0.12.0] - 2026-12-25

### Added

- `gravitywell-mcp`, a package that runs the MCP server with `uvx gravitywell-mcp`. It serves the Pi-holes the environment names, or else the saved ones, and `GRAVITYWELL_ACCESS` sets the access level.
- A one-click bundle for Claude Desktop, `gravitywell-mcp.mcpb`, attached to each release. It asks for the Pi-hole's address and an application password, and optionally a second Pi-hole's.
- `load_env()`, in `gravitywell.config`, loads the Pi-holes environment variables name, as `gravitywell --env` does: `PIHOLE_URL` and `PIHOLE_PASSWORD`, and the secondary's below. It returns the `PiHoleConfigs` that `load_config()` does, and `env_file=` reads a `.env` file.
- `gravitywell --env` and `--env-file` read a secondary from `PIHOLE_SECONDARY_URL`, `PIHOLE_SECONDARY_PASSWORD`, and `PIHOLE_SECONDARY_KEY_PIN` or `PIHOLE_SECONDARY_VERIFY`, so `gravitywell mcp` serves its two-Pi-hole tools and `gravitywell replicate` works without saved files. `--pihole secondary` works with them too.
- An entry in the MCP Registry, `io.github.slatecipher/gravitywell`, updated with each release.

### Changed

- `gravitywell --env` takes an empty `PIHOLE_KEY_PIN` or `PIHOLE_VERIFY` as not set, as Docker Compose passes a variable left out. An empty pin was an error.

### Removed

- The Docker setup in `docker/`, with its Caddy proxy and `install.sh`. To serve the tools to your network, run `gravitywell-mcp` behind an MCP gateway: see [Serving it to your network](https://github.com/slatecipher/gravitywell/blob/mainline/docs/mcp.md#serving-it-to-your-network). A setup already installed keeps working.

## [0.11.0] - 2026-12-20

### Added

- `dns_set_blocking_on_both`, an MCP tool that turns blocking on or off on both Pi-holes at once, with the same timer, such as to pause blocking for the network. The server serves it with a secondary and `--access destructive`. If one Pi-hole doesn't answer, it still changes the other, and says which failed.

### Changed

- Modeled on, and tested against, Pi-hole core v6.7, web v6.6.2 and FTL v6.9.1, which `PIHOLE_VERSIONS` records. The release changes no endpoint gravitywell wraps. From FTL 6.9.1, restarting FTL ends a timed blocking change, which `api.dns.set_blocking()` and the guide now say.

### Fixed

- `replicate()` and `gravitywell replicate` no longer copy whether the primary is blocking, `dns.blocking.active`. FTL 6.9 and older write a timed pause there, so replicating while the primary was paused turned the secondary's blocking off for good.

### Security

- The log methods and tools redact CSRF tokens and password hashes, as well as session IDs. With `debug.api` on, FTL 6.9 and older log them, so a model could read the hash and its salt and try to guess the password. FTL 6.9.1 no longer logs them.

## [0.10.0] - 2026-12-19

### Added

- Support for Python 3.15.
- Trust a Pi-hole's own HTTPS certificate by its key, rather than turning the check off: `gravitywell.tls.pihole_key(pin)` returns an `ssl.SSLContext` for `verify=` that trusts only the Pi-hole whose certificate has that public key, checked right after the handshake, before the password is sent, at any address, as the certificate names `pi.hole`. `gravitywell.tls.pihole_certificate()` trusts a certificate or its authority without the name check or Python 3.13's strict checks, and `gravitywell.tls.key_pin()` computes a pin. A Pi-hole renews its own certificate every 45 days by default, with a new key, which the pin then refuses: [Pin its key](https://github.com/slatecipher/gravitywell/blob/mainline/docs/connecting.md#pinning-its-key) explains how to keep one. gravitywell now depends on `cryptography`.
- `gravitywell trust HOST` prints a Pi-hole's certificate, its fingerprint and the pin of its key, sending nothing over the connection. `gravitywell trust --save primary`, or `--save secondary`, does it for a saved Pi-hole, at its saved URL, and saves the new pin once you trust it, keeping everything else: for after the Pi-hole renews its certificate.
- `gravitywell setup` updates the saved Pi-holes rather than replacing them: each question offers the saved answer, so Enter keeps it, a password included, and a saved pin the key still matches is kept without asking. `gravitywell setup --pihole primary`, or `secondary`, updates one Pi-hole and keeps the other. Saved files it can't read, such as gravitywell 0.7's, it offers to replace.
- `gravitywell setup` shows an `https://` Pi-hole's certificate and offers to trust its key, saved as `key_pin` in `config.toml`, in place of `verify`. `load_config()` reads it, and `--env` reads `PIHOLE_KEY_PIN`.

## [0.9.0] - 2026-12-14

### Changed

- gravitywell requires ClientX 0.17.0 (`clientx>=0.17.0`). Its AI tools describe a `time_range` argument by the endpoint's own words rather than `TimeRange`'s docstring, so `start` and `until` now say themselves that the query database keeps queries for 91 days by default and gets each one within about a minute.

## [0.8.0] - 2026-12-12

### Added

- `api.config.update_unchecked(changes)`, sync and async: `update()` without its checks, for code that knows the settings it changes. It takes any setting, the lists with methods of their own and `dns.port` included, in one `PATCH`, all or none, without reading the config first. It's not an AI tool. See [Settings](https://github.com/slatecipher/gravitywell/blob/mainline/docs/settings.md).
- A Pi-hole's error answer is decoded into `ErrorResponse`, from `gravitywell.models`, with `error.key`, `error.message` and `error.hint`: a `clientx.StatusError` holds it in `body`, so `error.body.error.message` gives the Pi-hole's reason. A wrong password at login gives a `SessionResponse` instead, whose new `session.message` is `password incorrect`. A body that's neither, such as a proxy's, leaves `body` as `None`.
- `gravitywell.config.load_config()` takes an optional `directory=`, the folder to read the saved Pi-holes from, in place of the default one.
- An optional `--config DIR`, given before the subcommand, reads and saves the Pi-holes' `config.toml` and `credentials.toml` in `DIR` itself, in place of the default folder, for every subcommand: `gravitywell --config DIR setup`, `gravitywell --config DIR mcp`. Without it, the saved Pi-holes stay where they were.
- An optional environment variable, `GRAVITYWELL_CONFIG_DIR`, chooses another folder for the saved Pi-holes, for `load_config()` and every `gravitywell` command. Without it, they stay where they were. Like `--config DIR`, the folder is used as given, with no `gravitywell` folder added. gravitywell uses the first of these that's set:
  1. `--config DIR`, or `directory=` in Python.
  2. `$GRAVITYWELL_CONFIG_DIR`.
  3. `$XDG_CONFIG_HOME/gravitywell`, when `XDG_CONFIG_HOME` is an absolute path.
  4. `~/.config/gravitywell`.

  See [Saved Pi-holes](https://github.com/slatecipher/gravitywell/blob/mainline/docs/connecting.md#saving-your-pi-holes).

### Changed

- **Breaking:** `--env` and `--env-file` are options of `gravitywell` itself, before the subcommand, not of `gravitywell mcp`:
  - `gravitywell mcp --env` becomes `gravitywell --env mcp`.
  - `gravitywell mcp --env-file FILE` becomes `gravitywell --env-file FILE mcp`.

  With them, `--pihole secondary` is an error, as the environment names one Pi-hole. `--pihole primary` is allowed now.
- Every command words its errors the same way, so some of `gravitywell replicate`'s and `gravitywell mcp`'s read differently:
  - A Pi-hole that can't be reached, or refuses a request, is named by its site, such as `https://pi.lan/`.
  - With nothing saved, the error names the folder it looked in.
- **Breaking:** the saved Pi-holes' passwords are in one `credentials.toml`, with a section for each Pi-hole, as in `config.toml`, so more Pi-holes can be saved later. gravitywell no longer reads `primary.env` and `secondary.env`. To move:
  1. Run `gravitywell setup` again, or `docker compose run --rm setup` in the Docker setup.
  2. Delete `primary.env` and `secondary.env`, which still hold the passwords.

  See [Saved Pi-holes](https://github.com/slatecipher/gravitywell/blob/mainline/docs/connecting.md#saving-your-pi-holes).
- gravitywell depends on `tomli-w` (`tomli-w>=1.0`), a small pure-Python package with no dependencies, which writes the saved Pi-holes' TOML files.
- **Breaking:** `gravitywell.config.load_config()` loads every saved Pi-hole at once, as a `PiHoleConfigs`, and `load_configs()` is gone:
  - `load_config()` becomes `load_config().primary`.
  - `load_config("secondary")` becomes `load_config().secondary`. It's `None` when no secondary is saved, where before it raised `ValueError`.
  - `load_configs()` becomes `load_config()`.

  It always checks a saved `[secondary]`, so a broken one raises even when you only use the primary.

### Fixed

- The `gravitywell` command's errors give the Pi-hole's own reason from the error ClientX decodes, so a refused login says why, such as `answered 401 (password incorrect)`, where it said `(Unauthorized)`.
- `replicate()` and `areplicate()` change the secondary's settings with `update_unchecked()`, so a refused change raises `clientx.StatusError` with the Pi-hole's reason decoded in `error.body`, as every other request does. Before, that one raw request raised httpx2's plain `HTTPStatusError`, without `body`.
- A failed login raises `clientx.StatusError`, as a failed request does, so `except clientx.StatusError` catches it too. Before, `PiHoleAuth` raised httpx2's plain `HTTPStatusError`. `StatusError` is an `httpx2.HTTPStatusError`, so code that catches that still catches a failed login. gravitywell requires ClientX 0.16.0 (`clientx>=0.16.0`), for its `raise_for_status()`.

## [0.7.2] - 2026-12-11

### Fixed

- `PiHoleAuth` logs in at `/api/auth` without the query string of the request that started the login. Before, when the first request had query parameters, such as `top_domains`, the login was sent to `/api/auth` with them, and so was the logout.

## [0.7.1] - 2026-12-07

### Fixed

- `PiHoleStats.uptime`, from `combine_stats()` and `acombine_stats()`, is now `ftl_uptime_ms`, so the name says what it measures and its unit, still FTL's uptime in milliseconds. The `insights_combined_stats` tool's results carry the new name: Claude Code shows a model a tool's results without the descriptions of their fields, and a model read `uptime` as the machine's, in seconds.

## [0.7.0] - 2026-12-07

### Added

- `gravitywell.combine_stats()` and `acombine_stats()`, which combine the last 24 hours' statistics of several Pi-holes as one network's. They add up the queries and their 10-minute history, work out the share blocked from the sums rather than averaging it, and count active clients once by IP address across the Pi-holes, as a device that uses two Pi-holes would otherwise count twice. Each Pi-hole's summary, blocking status, messages, updates and uptime stay its own, and a Pi-hole that doesn't answer is left out and listed in `failed`. They return a `CombinedStats`, with the new models `CombinedQueries`, `PiHoleStats` and `PiHoleFailure`. See [Several Pi-holes](https://github.com/slatecipher/gravitywell/blob/mainline/docs/statistics.md#combining-two-pi-holes-statistics). Thanks to [piholedisplay](https://github.com/Cerbrus/piholedisplay), an e-paper display for Pi-hole, whose totals across Pi-holes inspired it.
- The MCP server's read-only `insights_combined_stats` tool, in the `insights` area, so a model asked about the network's activity combines both Pi-holes. `gravitywell mcp` serves it for the saved primary when a secondary is saved, at every access level, and `create_server()` when given a `secondary=` client. See [Two Pi-holes](https://github.com/slatecipher/gravitywell/blob/mainline/docs/mcp.md#serving-two-pi-holes).

## [0.6.1] - 2026-12-07

### Security

- gravitywell needs ClientX 0.12.0 or later, up from 0.11.0. On it, the errors the AI tools and the MCP server send a model no longer include the value of an argument that fails validation, and a client's `repr` hides the username in its base URL as well as the password.

## [0.6.0] - 2026-12-06

### Changed

- **Breaking:** the insights tools moved from the clients to an `insights` area of their own: `api.explain_domain()`, `api.explain_client()` and `api.check_health()` are now `api.insights.explain_domain()`, `api.insights.explain_client()` and `api.insights.check_health()`, on `PiHole` and `AsyncPiHole`. Their AI tools, and so the MCP server's, are now `insights_explain_domain`, `insights_explain_client` and `insights_check_health`, in the `insights` area as before. See [Insights tools](https://github.com/slatecipher/gravitywell/blob/mainline/docs/ai-tools.md#insights-tools).
- gravitywell needs ClientX 0.11.0 or later, up from 0.8.0, whose resources can use the client's other resources, and so httpx2 2.17.0 or later, as ClientX does.

## [0.5.0] - 2026-12-04

### Added

- `gravitywell.config.load_configs()`, which loads every saved Pi-hole at once, as a `PiHoleConfigs` with a `primary` and a `secondary`, each a `PiHoleConfig`. Iterating over it yields each saved Pi-hole. The `secondary` is `None` when `config.toml` has no `[secondary]` section, and one with a wrong value raises, as `load_config("secondary")` would. It reads the same files as `load_config()`, which doesn't change. See [Saved Pi-holes](https://github.com/slatecipher/gravitywell/blob/mainline/docs/connecting.md#saving-your-pi-holes).
- `gravitywell.replicate()` and `areplicate()`, which copy a primary Pi-hole's rules, lists and settings to a secondary, once each call. They restore the primary's groups, lists, domain rules and clients onto the secondary from a Teleporter backup that stays in memory, wait for the secondary's FTL to restart, update its gravity (`update_gravity=False` skips it), and copy the `dns`, `resolver` and `database` settings that differ, such as local DNS records and upstreams. The secondary keeps its passwords, web server, DHCP and NTP settings, the settings of its own machine (`dns.interface`, `dns.listeningMode`, `dns.port`, `dns.reply` and `dns.hostRecord`), and those an environment variable sets. They return a `ReplicationReport` of the tables restored, the settings changed and skipped, and the gravity update. See [Replicas](https://github.com/slatecipher/gravitywell/blob/mainline/docs/connecting.md#copying-a-primary-to-a-secondary).
- `gravitywell replicate`, which copies the saved primary Pi-hole's rules, lists and settings to the saved secondary with `replicate()`, and prints what it restored, changed and skipped. `--no-gravity` skips the secondary's gravity update. See [Two Pi-holes](https://github.com/slatecipher/gravitywell/blob/mainline/docs/mcp.md#serving-two-pi-holes).
- The MCP server's `replicate_to_secondary` tool, in the `replicate` area, so a model can sync two Pi-holes when you ask it to. `gravitywell mcp` serves it for the saved primary when a secondary is saved and `--access` is `destructive`, and `create_server()` when given a `secondary=` client. Its errors say which Pi-hole failed, and to turn on `webserver.api.app_sudo` after a `403`, without a URL.

### Changed

- **Breaking:** the MCP server is now `gravitywell mcp`, a subcommand of the `gravitywell` command, in place of `gravitywell-mcp`, and `python -m gravitywell mcp` in place of `python -m gravitywell.mcp`. It still needs the `mcp` extra, and says so without it. Its options are fewer:
  - It serves the saved primary by default, or the saved Pi-hole `--pihole` names. Before, it needed `--pihole` or a URL.
  - `--env` serves the Pi-hole `PIHOLE_URL`, `PIHOLE_PASSWORD` and `PIHOLE_VERIFY` name, and `--env-file FILE` reads them from a `.env` file, as before. `--url` and `--verify` are gone: set `PIHOLE_URL` and `PIHOLE_VERIFY`.
  - `--access read|write|destructive`, `read` by default, replaces `--allow-writes` (`--access write`) and `--allow-destructive` (`--access destructive`).
  - `--http [HOST][:PORT]` replaces `--transport http --host HOST --port PORT`. `--http` alone serves at `127.0.0.1:8000`, and a host or port alone fills in the other, so `--http 9000` serves at `127.0.0.1:9000`. An IPv6 address goes in brackets, such as `[::1]:9000`.

  Change an app's configuration from `gravitywell-mcp --pihole primary --allow-writes` to `gravitywell mcp --access write`, for one. See [MCP server](https://github.com/slatecipher/gravitywell/blob/mainline/docs/mcp.md).
- **Breaking:** `gravitywell.mcp.create_server()` takes `access`, a `gravitywell.mcp.Access`, in place of `allow_writes` and `allow_destructive`, and an optional `secondary`. `Access` is a `StrEnum` of `READ` (the default), `WRITE` and `DESTRUCTIVE`, so `create_server(api, allow_writes=True)` becomes `create_server(api, access=Access.WRITE)`. `gravitywell.mcp.main` is gone.

## [0.4.0] - 2026-12-03

### Changed

- gravitywell requires ClientX 0.8.0 (`clientx>=0.8.0`), which joins a resource's prefix and a custom-method path such as `:batchDelete` without a slash. The batch deletes send the same requests as before.

## [0.3.0] - 2026-12-02

### Changed

- gravitywell requires ClientX 0.7.0 (`clientx>=0.7.0`), which checks every call's arguments against their types before sending a request. An argument that doesn't fit, such as a rule type other than `allow` or `deny`, a `timer` that isn't positive, or text for a count, raises `clientx.ArgumentError`, naming it in `error.parameter`, and nothing is sent. With ClientX 0.6, such a call went to the Pi-hole. **Breaking:** code that sent such an argument gets an `ArgumentError` in place of the Pi-hole's `httpx2.HTTPStatusError`, or in place of a request that went through. Code that uses ClientX 0.6 for clients of its own has to move to 0.7.0: see ClientX's [changelog](https://github.com/slatecipher/ClientX/blob/mainline/CHANGELOG.md).

## [0.2.0] - 2026-11-29

### Added

- `gravitywell.config.load_config()`, which loads a saved Pi-hole, the primary or an optional secondary, as a `PiHoleConfig`: its `url`, its `password`, which the `repr` leaves out, and `verify`, ready for a client's `verify=`. Each Pi-hole's URL and certificate check are in `config.toml`, and its password in `primary.env` or `secondary.env`, in `~/.config/gravitywell`, or `$XDG_CONFIG_HOME/gravitywell`. A missing file raises `FileNotFoundError`, and a wrong value `ValueError` that names the file. See [Saved Pi-holes](https://github.com/slatecipher/gravitywell/blob/mainline/docs/connecting.md#saving-your-pi-holes).

- `gravitywell-mcp --pihole primary`, or `--pihole secondary`, serves a saved Pi-hole, as `load_config()` loads it, rather than the one `PIHOLE_URL` and `PIHOLE_PASSWORD` name. With `--pihole`, the server ignores those variables and `PIHOLE_VERIFY`, and refuses `--url`, `--verify` and `--env-file`, so one Pi-hole's password never goes to another's URL. See [MCP server](https://github.com/slatecipher/gravitywell/blob/mainline/docs/mcp.md#serving-a-saved-pi-hole).
- `gravitywell`, a command in the core package, and `gravitywell setup`, which asks for a primary Pi-hole's URL and application password, and optionally a secondary's, logs in to check each, and saves them for `load_config()` and `gravitywell-mcp --pihole`, with the folder and files readable only by you. It says why a Pi-hole failed, such as a refused password, and asks before saving it anyway, or before replacing Pi-holes saved before. It also runs as `python -m gravitywell`.

### Changed

- `click` (`>=8.1`) is a dependency of gravitywell itself, for the `gravitywell` command, rather than only of the `mcp` extra. `import gravitywell` doesn't import it.
- `python-dotenv` (`>=1.1`) is a dependency of gravitywell itself, for `load_config()`, rather than only of the `mcp` extra.

## [0.1.1] - 2026-11-25

### Fixed

- Declare `httpx2` (`>=2.10.0`), which gravitywell imports directly, rather than relying on ClientX to install it.

## [0.1.0] - 2026-11-25

### Added

- `PiHole` and `AsyncPiHole`, clients for a Pi-hole's v6 REST API, with `api.info.version()` for the installed versions of the Pi-hole's components (`GET /api/info/version`). They take the Pi-hole's URL, such as `http://pi.hole`, a required `auth=`, and `verify=` and `transport=`. Each endpoint returns a model of its whole response body, from `gravitywell.models`, which extends `BaseResponse` and so has `took`, the seconds the Pi-hole took to process the request.
- `PiHoleAuth`, for a client's `auth=`, with a password, preferably an application password, or a function that returns it, called at each login, such as to read a secret file that changes. It logs in before the first request (`POST /api/auth`), sends the session in the `X-FTL-SID` header, logs in again once after a 401, and shares one login between concurrent requests. A failed login raises `httpx2.HTTPStatusError` with the login's response. Two-factor authentication isn't supported.
- Closing a client (`close()`, `aclose()`, or leaving its `with` block) logs out of its `PiHoleAuth` session, so it doesn't hold one of the Pi-hole's few sessions until it expires.
- `api.dns.blocking()` and `api.dns.set_blocking()`, to read and change whether the Pi-hole blocks ads and trackers, with an optional timer that switches the status back on its own (`GET` and `POST /api/dns/blocking`). AI tools mark `set_blocking` as destructive and idempotent.
- `api.info.system()`, `host()`, `sensors()`, `ftl()`, `database()` and `metrics()`: the Pi-hole machine's resource use, operating system and temperatures, FTL's database contents, privacy level and resource use, the query database's size, and FTL's DNS cache, reply and DHCP counters (`GET /api/info/...`).
- `api.info.messages()`, `message_count()` and `delete_messages(ids)`: the problems the Pi-hole reports on its diagnosis page, such as invalid regex rules, lists that failed to download or unreachable upstream servers, and deleting them once dealt with (`/api/info/messages`).
- `api.stats.summary()`, totals of the Pi-hole's queries (blocked, forwarded and cached, and by record type, status and reply), clients and blocklists, over the history it keeps, the last 24 hours by default (`GET /api/stats/summary`). The blocklists' last update is a `datetime` in UTC, or `None` when the Pi-hole doesn't know.
- `api.stats.top_domains()` and `api.stats.top_clients()`, the most queried domains and the clients that sent the most queries, ranked by permitted (domains) or all (clients) queries, or by blocked queries with `blocked=True`; `count=` sets how many, 10 by default (`GET /api/stats/top_domains` and `/api/stats/top_clients`). Their totals are `None` when the Pi-hole's privacy level hides the list.
- `api.stats.upstreams()`, `api.stats.query_types()` and `api.stats.recent_blocked()`: where queries went (blocked, cached, or which upstream DNS servers answered, with their response times), queries by record type, and the most recently blocked domains, newest first (`GET /api/stats/upstreams`, `/api/stats/query_types` and `/api/stats/recent_blocked`).
- `api.stats.database`, the same statistics over a time range of the Pi-hole's query database, which keeps queries for 91 days by default: `summary()`, `top_domains()`, `top_clients()`, `upstreams()` and `query_types()` (`GET /api/stats/database/...`). Each takes a `TimeRange`, with a `start` and an `until` that defaults to now, both `datetime`s with a timezone, sent to Pi-hole as Unix seconds.
- `api.history.activity()` and `api.history.clients()`, query counts and each client's query counts over the last 24 hours in 10-minute slots (`GET /api/history` and `/api/history/clients`), and `api.history.database`'s `activity()` and `clients()` over a `TimeRange` (`GET /api/history/database` and `/api/history/database/clients`). Slot times are `datetime`s in UTC.
- `api.search.lists(domain)`, the allow and deny rules and the blocklist and allowlist entries that match a domain, such as to see why it's blocked, with `partial=True` for entries that contain it and `count=` for how many of each kind, 20 by default (`GET /api/search/{domain}`).
- `api.explain_domain()`, `api.explain_client()` and `api.check_health()`, AI tools that each answer in one call what takes several endpoints: why a domain is blocked or allowed, who a client is and which groups it's in, and what's wrong with the Pi-hole, in plain words. `gravitywell-mcp` serves them by default, as `--areas insights`. Version replies now include each component's newest release, as `remote`.
- `gravitywell-mcp`, an MCP server for gravitywell's AI tools, with the `mcp` extra (`pip install "gravitywell[mcp]"`), and `gravitywell.mcp.create_server()` to build it from a client of your own. It serves the read-only tools unless `--allow-writes` or `--allow-destructive` allows more, only the API areas `--areas` names, over stdio or HTTP, and logs out when it stops. It reads its settings from the environment, or a `.env` file `--env-file` names. Each resource is tagged with its area.
- `api.sessions.list()` and `delete()`: the sessions logged in to the Pi-hole's API, to log out ones apps left open (`/api/auth/sessions`). `api.padd.summary()`: the Pi-hole's state in one call, as PADD shows it (`/api/padd`). `api.teleporter.export()` and `restore()`: Teleporter backups, for Python only, not AI tools (`/api/teleporter`).
- `api.config.settings()` and `update()`: read Pi-hole's settings with its own description of each, and change several at once, all or none, within the `dns`, `dhcp`, `ntp`, `resolver`, `database` and `debug` topics, the privacy level, and the statistics' exclusions and history. `api.config.reverse_servers()`, `add_reverse_server()` and `delete_reverse_server()` for conditional forwarding, and `static_leases()`, `add_static_lease()` and `delete_static_lease()` for static DHCP leases.
- `api.config.dns_records()`, `add_dns_record()` and `delete_dns_record()`, `cname_records()`, `add_cname_record()` and `delete_cname_record()`, and `upstreams()` and `set_upstreams()`: the Pi-hole's local DNS and CNAME records and its upstream DNS servers (`/api/config/dns/...`). Changing them with an application password needs the Pi-hole's `webserver.api.app_sudo` setting.
- `api.action.update_gravity()`, `restart_dns()`, `flush_logs()` and `flush_network()` (`/api/action/...`): update gravity from the lists, restart FTL, delete the last 24 hours of queries, and forget the network's devices. A gravity update returns its output as a terminal shows it, and whether it succeeded, which Pi-hole only says inside its output.
- `api.logs.dnsmasq()`, `ftl()` and `webserver()`: the newest lines of the DNS resolver's, FTL's and the web server's logs (`/api/logs/...`), with `next_id` to poll for new lines and `lines` to keep only the newest. Session IDs, which FTL logs with its `debug.api` setting on, read as `<redacted>`.
- `api.network.devices()`, `delete_device()`, `gateway()`, `interfaces()` and `routes()`: the devices the Pi-hole has seen, with their addresses, hostnames and activity, and its machine's gateway, interfaces and routes (`/api/network/...`). `api.dhcp.leases()` and `delete_lease()`: the DHCP server's leases (`/api/dhcp/leases`).
- `api.queries.log()`, the query log, newest first (`GET /api/queries`): filter by a `TimeRange`, domain, client IP or name, and upstream (with `*` wildcards), and by record type, status, reply and DNSSEC status; read the query database with `disk=True`; page with `count`, `start` and `cursor`. Each query's `list_id` is split into `rule_id` and `list_id`. `api.queries.suggestions()` lists values to filter by (`GET /api/queries/suggestions`).
- `api.domains`, the allow and deny rules for domains: `list()`, `get()`, `add()` (one domain or several, reporting which were saved), `update()`, `move()` (to another type or kind), `delete()` and `batch.delete()` (`/api/domains`). AI tools mark adding as safe, and updating, moving and deleting as destructive.
- `api.lists`, the blocklists and allowlists the Pi-hole subscribes to: `list()`, `get()`, `add()` (one URL or several, reporting which were saved), `update()`, `delete()` and `batch.delete()` (`/api/lists`). Each list shows its domain count and how its last download went.
- `api.groups`, the groups of clients that rules and lists apply to: `list()`, `get()`, `add()` (one name or several, reporting which were saved), `update()`, `rename()`, `delete()` and `batch.delete()` (`/api/groups`). `delete()` and `batch.delete()` refuse to delete the Default group, found by its ID even when renamed, with an `ArgumentError`: Pi-hole would re-create it empty, detaching every rule, list and client in it.
- `api.clients`, the clients the Pi-hole recognizes by IP address, subnet, MAC address, hostname or interface, and the groups they're in: `list()`, `get()`, `add()` (one or several, reporting which were saved), `update()`, `delete()`, `batch.delete()`, and `suggestions()` for devices seen but not configured yet (`/api/clients`).
- `gravitywell.PIHOLE_VERSIONS`, the Pi-hole release gravitywell was modeled on and tested against: core v6.6, web v6.6.1 and FTL v6.9, keyed by component as `api.info.version()` names them.

[Unreleased]: https://github.com/slatecipher/gravitywell/compare/v0.12.0...HEAD
[0.12.0]: https://github.com/slatecipher/gravitywell/compare/v0.11.0...v0.12.0
[0.11.0]: https://github.com/slatecipher/gravitywell/compare/v0.10.0...v0.11.0
[0.10.0]: https://github.com/slatecipher/gravitywell/compare/v0.9.0...v0.10.0
[0.9.0]: https://github.com/slatecipher/gravitywell/compare/v0.8.0...v0.9.0
[0.8.0]: https://github.com/slatecipher/gravitywell/compare/v0.7.2...v0.8.0
[0.7.2]: https://github.com/slatecipher/gravitywell/compare/v0.7.1...v0.7.2
[0.7.1]: https://github.com/slatecipher/gravitywell/compare/v0.7.0...v0.7.1
[0.7.0]: https://github.com/slatecipher/gravitywell/compare/v0.6.1...v0.7.0
[0.6.1]: https://github.com/slatecipher/gravitywell/compare/v0.6.0...v0.6.1
[0.6.0]: https://github.com/slatecipher/gravitywell/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/slatecipher/gravitywell/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/slatecipher/gravitywell/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/slatecipher/gravitywell/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/slatecipher/gravitywell/compare/v0.1.1...v0.2.0
[0.1.1]: https://github.com/slatecipher/gravitywell/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/slatecipher/gravitywell/releases/tag/v0.1.0
