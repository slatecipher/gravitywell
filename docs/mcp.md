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

The server serves one Pi-hole: the saved primary, the saved Pi-hole `--pihole` names, or with `--env`, the one the environment names. The password is never an option, which would show it in process listings. Use an [application password](connecting.md#passwords).

### Saved Pi-holes

Save a primary Pi-hole, and optionally a secondary, with `gravitywell setup`, which asks for each one's URL and application password and logs in to check them. It's in the core package, so it needs no extra:

```bash
uvx gravitywell setup
```

[Saved Pi-holes](connecting.md#saved-pi-holes) shows the files it writes, to write them by hand instead. Then `gravitywell mcp` serves the primary, and `gravitywell mcp --pihole secondary` the secondary. The server reads only the saved files, never `PIHOLE_URL` or `PIHOLE_PASSWORD`, so one Pi-hole's password never goes to another's URL. A saved Pi-hole it can't load stops it, with an error that names the file to fix.

### Two Pi-holes

Serving the primary with a secondary saved, the server adds `insights_combined_stats`, which [combines](statistics.md#several-pi-holes) both Pi-holes' statistics of the last 24 hours, so a model asked how much the network blocked, or how many devices it has, doesn't answer from one Pi-hole's share, or count a device that uses both twice. It's read-only, so every access level serves it.

With `--access destructive`, the server also adds `replicate_to_secondary`, which [copies](connecting.md#replicas) the primary's groups, lists, domain rules and clients, and its DNS settings, to the secondary. It copies once, when called: make changes through the primary, then ask the model to sync the Pi-holes, each time. The secondary keeps its own passwords, web server, DHCP and network settings. `gravitywell replicate` does the same from the command line, without a model, such as from cron.

### The environment

With `--env`, the server serves the Pi-hole the environment names, such as in a container or from a secret manager, rather than a saved one. `--env-file` reads the variables from a `.env` file:

| Variable | What it sets |
|---|---|
| `PIHOLE_URL` | The Pi-hole's URL, such as `http://pi.hole`. Required. |
| `PIHOLE_PASSWORD` | Its password, preferably an application password. Required. |
| `PIHOLE_VERIFY` | How to check an HTTPS certificate: `true` (the default), `false`, or the path of a CA file, such as the Pi-hole's `tls_ca.crt`, which Python 3.13 and later refuse. See [HTTPS](connecting.md#https). |

Variables already in the environment win over the file's, and the file's values are read as written, so a password with a `$` in it stays intact. A server started this way serves one Pi-hole, without `replicate_to_secondary`.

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

It runs `gravitywell mcp` [over HTTP](#http-transport) behind [Caddy](https://caddyserver.com), which asks for a bearer token, and prints the `claude mcp add` command that connects Claude Code to it. [Running gravitywell in Docker](../docker/README.md) covers setting it up by hand, upgrades, and security.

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
| `--pihole primary\|secondary` | `primary` | The [saved Pi-hole](#saved-pi-holes) to serve. The primary can [replicate](#two-pi-holes) onto the secondary. Not with `--env` or `--env-file`. |
| `--env` | | Serves the Pi-hole [the environment](#the-environment) names, rather than a saved one. |
| `--env-file FILE` | | Like `--env`, reading `PIHOLE_URL`, `PIHOLE_PASSWORD` and `PIHOLE_VERIFY` from a `.env` file. |
| `--access read\|write\|destructive` | `read` | What the tools may do: see [Access levels](#access-levels). With [tokens](#tokens), the most any token gets, and each token's own level by default. |
| `--areas LIST` | every area | The [areas](#areas) to serve, comma-separated. With [tokens](#tokens), the most any token gets. |
| `--http [HOST][:PORT]` | stdio | Serves [over HTTP](#http-transport), rather than over stdio, at `127.0.0.1:8000`, or the host or port given in its place. With [tokens](#tokens) saved, it requires one. |

`python -m gravitywell mcp` runs the same command.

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

An IPv6 address goes in brackets, as in a URL: without them, its colons would read as a port's, so `--http ::1` is refused. Without [tokens](#tokens), the HTTP transport has no authentication: anyone who can reach its address can use the Pi-hole through it, with the tools it serves. Keep it on `127.0.0.1`, the default, or save a token. For any other address without tokens, it prints a warning.

To serve it to other machines, save a token for each person or app, or put it behind a proxy that checks one, as the [Docker setup](#on-a-server-in-docker) does.

## Tokens

With tokens saved, `gravitywell mcp --http` refuses a request without one, answering `401`, and offers each token only the tools its access level and areas allow. One server can then give one person every tool and another only the statistics. `gravitywell token` manages them, in the core package:

```bash
gravitywell token add alice --access destructive
gravitywell token add guest --access read --areas insights,stats
gravitywell token list
gravitywell token remove guest
```

`token add` prints the new token once, alone on standard output, so `TOKEN=$(gravitywell token add guest)` captures it: copy it into the MCP client then, as it isn't shown again. The name, up to 64 letters, digits, `-` and `_`, appears in the server's log with each tool call. `--access` is `read` by default, and `--areas` every area. To change a token's access, remove it and add it again.

A client sends its token in a header. For Claude Code:

```bash
claude mcp add --transport http pihole http://192.168.1.10:8000/mcp \
  --header "Authorization: Bearer $TOKEN"
```

How it behaves:

- The tokens are saved in `tokens.toml`, in the same folder as the [saved Pi-holes](#saved-pi-holes), readable only by you. It holds each token's name, access level, areas and SHA-256 hash, never the token itself.
- A running server reads the tokens when it starts: restart it after adding or removing one.
- `--access` and `--areas` cap every token: `gravitywell mcp --http 0.0.0.0 --access write` serves no destructive tool, whatever the tokens allow. Left out, each token's own level and areas apply.
- Removing the last token leaves `tokens.toml` empty, and the server then refuses every request, rather than serving without tokens. Delete the file to serve without them again.
- Tokens apply only over HTTP: over stdio, the app that launches the server is the only client.
- Plain HTTP sends the token unencrypted: on a network you don't trust, put the server behind HTTPS or a VPN.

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

Pass `tokens=` to require [tokens](#tokens) over HTTP: `gravitywell.config.load_tokens()` loads the saved ones, as `TokenConfig`s, and raises `FileNotFoundError` when none were ever saved. `access` and `areas` then cap every token, so pass `access=Access.DESTRUCTIVE` for a token's destructive level to apply. An empty list refuses every request. FastMCP's in-memory `Client(server)` sends no token, so it sees no tools.
