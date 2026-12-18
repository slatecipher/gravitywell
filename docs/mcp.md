# MCP server

`gravitywell mcp` serves gravitywell's [AI tools](ai-tools.md) over the [Model Context Protocol](https://modelcontextprotocol.io), so Claude Code, Claude Desktop and other MCP clients can check on and manage a Pi-hole. Ask "why is this site blocked?", "which device is making all these queries?" or "is my Pi-hole healthy?", and the model calls the tools that answer it. With two Pi-holes, ask it to sync them, too.

It serves read-only tools unless you allow more, and only the API areas you choose. It runs on your own machine, launched by the app, or [on a server, in Docker](#on-a-server-in-docker), for every computer on your network.

## Install

The server is in the `mcp` extra:

```bash
pip install "gravitywell[mcp]"
```

Or let [uv](https://docs.astral.sh/uv/) run it without installing it first, as the examples below do: `uvx --from "gravitywell[mcp]" gravitywell mcp`. Without the extra, `gravitywell mcp` says to install it.

## Configure

The server serves one Pi-hole: the saved primary, the saved Pi-hole `--pihole` names, or with `gravitywell --env mcp`, the one the environment names. The password is never an option, which would show it in process listings. Use an [application password](connecting.md#passwords).

### Saved Pi-holes

Save a primary Pi-hole, and optionally a secondary, with `gravitywell setup`, which asks for each one's URL and application password and logs in to check them. It's in the core package, so it needs no extra:

```bash
uvx gravitywell setup
```

[Saved Pi-holes](connecting.md#saved-pi-holes) shows the files it writes, to write them by hand instead. Then `gravitywell mcp` serves the primary, and `gravitywell mcp --pihole secondary` the secondary. They're in `~/.config/gravitywell` by default. To keep them in another folder, put `--config DIR` before the subcommand, as in `gravitywell --config DIR setup` and `gravitywell --config DIR mcp`, or set `GRAVITYWELL_CONFIG_DIR`: [Where they're saved](connecting.md#where-theyre-saved) gives the order gravitywell checks them in. The server reads only the saved files, never `PIHOLE_URL` or `PIHOLE_PASSWORD`, so one Pi-hole's password never goes to another's URL. A saved Pi-hole it can't load stops it, with an error that names the file to fix.

### Two Pi-holes

Serving the primary with a secondary saved, the server adds `insights_combined_stats`, which [combines](statistics.md#several-pi-holes) both Pi-holes' statistics of the last 24 hours, so a model asked how much the network blocked, or how many devices it has, doesn't answer from one Pi-hole's share, or count a device that uses both twice. It's read-only, so every access level serves it.

With `--access destructive`, the server also adds `replicate_to_secondary`, which [copies](connecting.md#replicas) the primary's groups, lists, domain rules and clients, and its DNS settings, to the secondary. It copies once, when called: make changes through the primary, then ask the model to sync the Pi-holes, each time. The secondary keeps its own passwords, web server, DHCP and network settings. `gravitywell replicate` does the same from the command line, without a model, such as from cron.

### The environment

With `--env`, which goes before the subcommand, as in `gravitywell --env mcp`, the server serves the Pi-hole the environment names, such as in a container or from a secret manager, rather than a saved one. `gravitywell --env-file FILE mcp` reads the variables from a `.env` file:

| Variable | What it sets |
|---|---|
| `PIHOLE_URL` | The Pi-hole's URL, such as `http://pi.hole`. Required. |
| `PIHOLE_PASSWORD` | Its password, preferably an application password. Required. |
| `PIHOLE_KEY_PIN` | The pin of the Pi-hole's key, which `gravitywell trust HOST` prints, to trust its own HTTPS certificate by. Not with `PIHOLE_VERIFY`. See [Pin its key](connecting.md#pin-its-key). |
| `PIHOLE_VERIFY` | How to check an HTTPS certificate: `true` (the default), `false`, or the path of a CA file, such as the Pi-hole's `tls_ca.crt`, which Python 3.13 and later refuse. See [HTTPS](connecting.md#https). |

Variables already in the environment win over the file's, and the file's values are read as written, so a password with a `$` in it stays intact. A server started this way serves one Pi-hole, without `replicate_to_secondary`, and `--pihole secondary` is an error.

## Add it to an app

**Claude Code:** add it for every project with `claude mcp add`:

```bash
claude mcp add --scope user pihole -- \
  uvx --from "gravitywell[mcp]" gravitywell mcp
```

To sync two Pi-holes, add `--access destructive`. To manage the secondary on its own, add a second server, such as `pihole-secondary`, with `--pihole secondary`.

**Claude Desktop, or a project's `.mcp.json` in Claude Code:** add it to the `mcpServers` of the app's configuration file, which Claude Desktop opens from **Settings › Developer › Edit Config**.

```json
{
  "mcpServers": {
    "pihole": {
      "command": "uvx",
      "args": ["--from", "gravitywell[mcp]", "gravitywell", "mcp"]
    }
  }
}
```

**Other MCP clients:** have them run `gravitywell mcp` with the same arguments: it speaks MCP over stdio, the default. Or serve it [over HTTP](#http-transport).

Restart the app, or reconnect the server, after changing its options: the tools are chosen when it starts.

## On a server, in Docker

To serve the tools from one machine to the others on your network, such as a home server next to your Pi-hole, use the repository's Docker setup. One command downloads it into a new `gravitywell` folder, saves your Pi-holes, asks for the [access level](#access-levels) and starts it:

```bash
curl -fsSL https://raw.githubusercontent.com/slatecipher/gravitywell/mainline/docker/install.sh | sh
```

It runs `gravitywell mcp` [over HTTP](#http-transport) behind [Caddy](https://caddyserver.com), which asks for a bearer token, since the HTTP transport has none, and prints the `claude mcp add` command that connects Claude Code to it. [Running gravitywell in Docker](../docker/README.md) covers setting it up by hand, upgrades, and security.

## Access levels

`--access` sets what the tools may do. Each level includes the ones before it:

| `--access` | Tools served |
|---|---|
| `read`, the default | The read-only tools: they change nothing. |
| `write` | Also the tools that only add, and delete or overwrite nothing: `domains_add`, `lists_add`, `groups_add`, `clients_add`, `config_add_dns_record`, `config_add_cname_record`, `config_add_reverse_server` and `config_add_static_lease`. |
| `destructive` | Every tool, including those that delete, update, overwrite, flush or restart, such as `domains_delete`, `dns_set_blocking`, `config_update` and `action_restart_dns`, and `replicate_to_secondary` with a secondary saved. |

Start read-only, and allow more when you need it. Most MCP clients also ask you before they run a tool. With an application password, the Pi-hole's [`app_sudo`](connecting.md#settings-that-need-app_sudo) setting is a second guard: with it off, no tool can change settings or sessions, or replicate.

## Areas

`--areas` serves only the tools of the areas it names, comma-separated, such as `--areas insights,stats,queries`: fewer tools leave a model less to choose from, and less to read. Every area by default.

These sets cover common uses:

| Use | `--areas` | Access |
|---|---|---|
| Monitoring: whether the Pi-hole is all right, what it's doing, why a site is blocked, which device sends which queries | `insights,padd,stats,queries,info` | Read-only is enough. |
| Blocking and allowing sites | `insights,search,domains,lists,dns` | `--access write` adds rules and lists; `--access destructive` also changes and removes them, and pauses blocking. |
| Local DNS and DHCP: local records, static leases, the devices on the network | `insights,config,dhcp,network` | `--access write` adds records and leases; `--access destructive` also deletes them and changes the upstream servers and other settings. |
| Two Pi-holes: change the primary, then sync the secondary | add `replicate` to any set | `--access destructive`. |

For example, to serve the monitoring set:

```bash
gravitywell mcp --areas insights,padd,stats,queries,info
```

Keep `insights` in any set: the server's instructions point the model to its tools first. Sets combine, too: add `logs` to the monitoring set when you're troubleshooting.

Every area:

| Area | Tools |
|---|---|
| `action` | Gravity updates, restarting FTL, flushing the query log or the network table. |
| `clients` | The clients the Pi-hole recognizes, and their groups. |
| `config` | Local DNS and CNAME records, upstream servers, reverse servers, static leases, and other settings. |
| `dhcp` | The DHCP server's leases. |
| `dns` | The blocking status, and switching it. |
| `domains` | Allow and deny rules. |
| `groups` | Groups of clients. |
| `history` | Query counts over time. |
| `info` | Versions, the machine's resources and sensors, FTL's state, diagnosis messages. |
| `insights` | `insights_explain_domain`, `insights_explain_client` and `insights_check_health`, which answer in one call what takes several, and `insights_combined_stats` with a secondary saved. |
| `lists` | Blocklists and allowlists. |
| `logs` | The DNS resolver's, FTL's and the web server's logs. |
| `network` | The devices the Pi-hole has seen, and its machine's interfaces, routes and gateway. |
| `padd` | The Pi-hole's state in one call, as PADD shows it. |
| `queries` | The query log, and values to filter it by. |
| `replicate` | `replicate_to_secondary`, which copies the primary's rules, lists and DNS settings to the saved secondary. See [Two Pi-holes](#two-pi-holes). |
| `search` | The rules and list entries that match a domain. |
| `sessions` | The sessions logged in to the API. |
| `stats` | Totals and top lists, over the last 24 hours or a time range. |

The [API reference](reference.md) lists each area's tools.

## Options

| Option | Default | What it does |
|---|---|---|
| `--pihole primary\|secondary` | `primary` | The [saved Pi-hole](#saved-pi-holes) to serve. The primary can [replicate](#two-pi-holes) onto the secondary. |
| `--access read\|write\|destructive` | `read` | What the tools may do: see [Access levels](#access-levels). |
| `--areas LIST` | every area | The [areas](#areas) to serve, comma-separated. |
| `--http [HOST][:PORT]` | stdio | Serves [over HTTP](#http-transport), rather than over stdio, at `127.0.0.1:8000`, or the host or port given in its place. |

`python -m gravitywell mcp` runs the same command. These options of `gravitywell` itself go before `mcp`, and choose where the Pi-holes come from for every subcommand:

| Option | What it does |
|---|---|
| `--config DIR` | Reads the [saved Pi-holes](#saved-pi-holes) from `DIR`. It comes first in [the order gravitywell chooses the folder in](connecting.md#where-theyre-saved), ahead of `GRAVITYWELL_CONFIG_DIR` and the default, `~/.config/gravitywell`. |
| `--env` | Uses the Pi-hole [the environment](#the-environment) names, rather than a saved one. Not with `--config`. |
| `--env-file FILE` | Like `--env`, reading `PIHOLE_URL`, `PIHOLE_PASSWORD`, `PIHOLE_KEY_PIN` and `PIHOLE_VERIFY` from a `.env` file. |

## HTTP transport

`--http` serves the tools at `http://127.0.0.1:8000/mcp`, for an app that connects to a server rather than launching one:

```bash
gravitywell mcp --http
```

Give it a host, a port or both, and it fills in the part left out from `127.0.0.1:8000`:

| `--http …` | Serves at |
|---|---|
| (nothing) | `127.0.0.1:8000` |
| `9000` or `:9000` | `127.0.0.1:9000` |
| `localhost` | `localhost:8000` |
| `0.0.0.0:9000` | every address, on port `9000` |
| `[::1]` or `[::1]:9000` | IPv6: `::1`, on port `8000` or `9000` |

An IPv6 address goes in brackets, as in a URL: without them, its colons would read as a port's, so `--http ::1` is refused. The HTTP transport has no authentication: anyone who can reach its address can use the Pi-hole through it, with the tools it serves. Keep it on `127.0.0.1`, the default. For any other address, it prints a warning.

To serve it to other machines, put it behind a proxy that checks a token, as the [Docker setup](#on-a-server-in-docker) does.

## How it behaves

- It logs in to each Pi-hole on the first tool call that needs it, reuses that session, and logs out when it stops.
- Its instructions tell the model what a Pi-hole is, to start with `insights_check_health` for health and `padd_summary` for activity, to use `insights_explain_domain` and `insights_explain_client` for the questions they answer, that times are in UTC, with a secondary, to use `insights_combined_stats` for the network's activity, and with `replicate_to_secondary`, to make changes through the primary and sync when asked.
- A tool that fails returns an error the model can read and act on, such as the setting to turn on after a `403`. Errors never include the session or the password.

## Building your own server

`gravitywell.mcp.create_server()` builds the same server from a client of your own, as a FastMCP server, so you can add tools of your own, or serve it your way:

<!-- docs_src/mcp/create_server.py -->
```python
import os

from gravitywell import AsyncPiHole, PiHoleAuth
from gravitywell.mcp import Access, create_server

api = AsyncPiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"]))
server = create_server(api, areas=["insights", "stats", "queries", "dns"], access=Access.WRITE)


@server.tool
def household() -> str:
    """Describe the household network: who uses which device."""
    return "192.168.1.50 is the kids' tablet; 192.168.1.20 is the work laptop."


if __name__ == "__main__":
    server.run()  # stdio; the server logs out of the Pi-hole when it stops
```

It takes an `AsyncPiHole`, and the same choices as the command: `areas`, and `access`, an `Access`: `Access.READ` (the default), `Access.WRITE` or `Access.DESTRUCTIVE`. `Access` is a `StrEnum`, so its value, such as `"write"`, works too. An unknown area or access level raises a `ValueError` that lists them. Pass `secondary=`, another `AsyncPiHole`, to add `insights_combined_stats`, and `replicate_to_secondary` with `Access.DESTRUCTIVE`. The server closes the clients, logging out, when it stops.
