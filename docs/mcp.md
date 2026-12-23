# MCP server

`gravitywell mcp` serves gravitywell's [AI tools](ai-tools.md) over the [Model Context Protocol](https://modelcontextprotocol.io). Claude Code, Claude Desktop and other MCP clients can then check on and manage a Pi-hole. Ask "why is this site blocked?" or "is my Pi-hole healthy?", and the model calls the tools that answer it.

It serves read-only tools unless you allow more. It runs on your own machine, launched by the app, or [on a server in Docker](#running-it-on-a-server-in-docker).

## Installing it

The server is in the `mcp` extra:

```bash
pip install "gravitywell[mcp]"
```

[uv](https://docs.astral.sh/uv/) runs it without installing it first, as the examples below do:

```bash
uvx --from "gravitywell[mcp]" gravitywell mcp
```

## Serving a saved Pi-hole

To give the server your Pi-hole, save it once with `gravitywell setup`. It needs no extra:

```bash
uvx gravitywell setup
```

It asks for the URL and an [application password](connecting.md#using-an-application-password), and logs in to check them. `gravitywell mcp` then serves the saved primary.

To serve the secondary on its own, run `gravitywell mcp --pihole secondary`. To keep the saved Pi-holes elsewhere, see [Saving them elsewhere](connecting.md#saving-them-elsewhere).

The password is never an option, since it would show in process listings. The server reads only the saved files, so one Pi-hole's password never goes to another's URL.

## Serving two Pi-holes

With a secondary saved, or [named by the environment](#naming-a-secondary), the server adds `insights_combined_stats`. It [combines](statistics.md#combining-two-pi-holes-statistics) both Pi-holes' statistics, so a model asked how much the network blocked doesn't answer from one Pi-hole's share. It's read-only.

With `--access destructive`, it also adds two tools:

- **`dns_set_blocking_on_both`** turns blocking on or off on both Pi-holes at once, such as to [pause it](blocking.md#pausing-both-pi-holes) for the network. If one doesn't answer, it still changes the other, and says which failed.
- **`replicate_to_secondary`** [copies](connecting.md#copying-a-primary-to-a-secondary) the primary's rules, lists and DNS settings to the secondary. It copies once, when called, so make changes through the primary, then ask the model to sync.

`gravitywell replicate` does the same without a model, such as from cron.

## Serving the Pi-hole the environment names

To serve a Pi-hole from environment variables, such as in a container or from a secret manager, put `--env` before the subcommand:

```bash
gravitywell --env mcp
```

| Variable | What it sets |
|---|---|
| `PIHOLE_URL` | The Pi-hole's URL, such as `http://pi.hole`. Required. |
| `PIHOLE_PASSWORD` | Its password, preferably an application password. Required. |
| `PIHOLE_KEY_PIN` | The [pin of its key](connecting.md#pinning-its-key), to trust its own HTTPS certificate. |
| `PIHOLE_VERIFY` | `true`, the default, `false`, or a CA file's path. See [Connecting over HTTPS](connecting.md#connecting-over-https). |

Set `PIHOLE_KEY_PIN` or `PIHOLE_VERIFY`, not both.

### Naming a secondary

To [serve two Pi-holes](#serving-two-pi-holes), set the secondary's variables too:

| Variable | What it sets |
|---|---|
| `PIHOLE_SECONDARY_URL` | The secondary's URL. |
| `PIHOLE_SECONDARY_PASSWORD` | Its own password. |
| `PIHOLE_SECONDARY_KEY_PIN` | The pin of its key. |
| `PIHOLE_SECONDARY_VERIFY` | Its certificate check, like `PIHOLE_VERIFY`. |

The URL and the password go together: with only one of them, the server stops and names the one that's missing.

### From a `.env` file

To read the variables from a file, use `--env-file`:

```bash
gravitywell --env-file pihole.env mcp
```

Variables already set win over the file's. The file's values are read as written, so a `$` in a password stays intact.

## Adding it to Claude Code

To use it in every project, add it with `claude mcp add`:

```bash
claude mcp add --scope user pihole -- \
  uvx --from "gravitywell[mcp]" gravitywell mcp
```

To sync two Pi-holes, add `--access destructive`. To manage the secondary on its own, add a second server, such as `pihole-secondary`, with `--pihole secondary`.

## Adding it to Claude Desktop

To use it in Claude Desktop, or in a project's `.mcp.json` in Claude Code, add it to `mcpServers`:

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

Claude Desktop opens its configuration file from **Settings › Developer › Edit Config**.

Other MCP clients run `gravitywell mcp` with the same arguments. It speaks MCP over stdio by default, or [over HTTP](#serving-it-over-http).

> [!NOTE]
> The tools are chosen when the server starts. Restart the app, or reconnect the server, after changing its options.

## Running it on a server in Docker

To serve the tools to every computer on your network from one machine, such as a home server, use the repository's Docker setup:

```bash
curl -fsSL https://raw.githubusercontent.com/slatecipher/gravitywell/mainline/docker/install.sh | sh
```

It downloads the setup into a new `gravitywell` folder, saves your Pi-holes, asks for the [access level](#choosing-what-the-tools-may-do), and starts it. It then prints the `claude mcp add` command that connects Claude Code to it.

The server runs [over HTTP](#serving-it-over-http) behind [Caddy](https://caddyserver.com), which asks for a bearer token. [Running gravitywell in Docker](../docker/README.md) covers setting it up by hand, upgrades and security.

## Choosing what the tools may do

`--access` sets what the tools may do. Each level includes the ones before it:

| `--access` | Tools served |
|---|---|
| `read`, the default | The read-only tools, which change nothing. |
| `write` | Also the tools that only add, such as `domains_add`. |
| `destructive` | Every tool, such as `domains_delete`, `dns_set_blocking` and `action_restart_dns`. |

Start read-only, and allow more when you need it. Most MCP clients also ask you before they run a tool.

With an application password, [`app_sudo`](connecting.md#turning-on-app_sudo) is a second guard. With it off, no tool can change settings or sessions, or replicate.

## Serving fewer tools

To leave a model fewer tools to choose from, and less to read, name the areas to serve:

```bash
gravitywell mcp --areas insights,padd,stats,queries,info
```

Every area is served by default. These sets cover common uses:

| Use | `--areas` | `--access` |
|---|---|---|
| Monitoring | `insights,padd,stats,queries,info` | `read` |
| Blocking and allowing sites | `insights,search,domains,lists,dns` | `write` adds; `destructive` changes and removes |
| Local DNS and DHCP | `insights,config,dhcp,network` | `write` adds; `destructive` changes and removes |
| Syncing two Pi-holes | any set, and `replicate` | `destructive` |

Keep `insights` in any set: the server's instructions point the model to it first. Sets combine, so add `logs` to monitoring when you're troubleshooting.

### Every area

| Area | Tools |
|---|---|
| `action` | Gravity updates, restarting FTL, flushing the query log or the network table. |
| `clients` | The clients the Pi-hole recognizes, and their groups. |
| `config` | Local DNS and CNAME records, upstream servers, reverse servers, static leases, other settings. |
| `dhcp` | The DHCP server's leases. |
| `dns` | The blocking status, and switching it, and `dns_set_blocking_on_both` with a secondary. |
| `domains` | Allow and deny rules. |
| `groups` | Groups of clients. |
| `history` | Query counts over time. |
| `info` | Versions, resources, sensors, FTL's state, diagnosis messages. |
| `insights` | The tools that answer in one call, and `insights_combined_stats` with a secondary. |
| `lists` | Blocklists and allowlists. |
| `logs` | The DNS resolver's, FTL's and the web server's logs. |
| `network` | The devices the Pi-hole has seen, and its machine's interfaces and routes. |
| `padd` | The Pi-hole's state in one call, as PADD shows it. |
| `queries` | The query log, and values to filter it by. |
| `replicate` | `replicate_to_secondary`. See [Serving two Pi-holes](#serving-two-pi-holes). |
| `search` | The rules and list entries that match a domain. |
| `sessions` | The sessions logged in to the API. |
| `stats` | Totals and top lists, over the last 24 hours or a time range. |

The [API reference](reference.md) lists each area's tools.

## Serving it over HTTP

For an app that connects to a server rather than launching one, serve it over HTTP:

```bash
gravitywell mcp --http
```

It serves at `http://127.0.0.1:8000/mcp`. Give a host, a port or both, and it fills in the rest:

| `--http …` | Serves at |
|---|---|
| (nothing) | `127.0.0.1:8000` |
| `9000` or `:9000` | `127.0.0.1:9000` |
| `localhost` | `localhost:8000` |
| `0.0.0.0:9000` | every address, on port `9000` |
| `[::1]` or `[::1]:9000` | IPv6 `::1`, on port `8000` or `9000` |

An IPv6 address goes in brackets, as in a URL, so `--http ::1` is refused.

> [!WARNING]
> The HTTP transport has no authentication: anyone who can reach its address can use the Pi-hole through it. Keep it on `127.0.0.1`, or put it behind a proxy that checks a token, as the [Docker setup](#running-it-on-a-server-in-docker) does.

## Command options

| Option | Default | What it does |
|---|---|---|
| `--pihole primary\|secondary` | `primary` | The Pi-hole to serve, [saved](#serving-a-saved-pi-hole) or named by the environment. |
| `--access read\|write\|destructive` | `read` | [What the tools may do](#choosing-what-the-tools-may-do). |
| `--areas LIST` | every area | The [areas](#serving-fewer-tools) to serve, comma-separated. |
| `--http [HOST][:PORT]` | stdio | Serves [over HTTP](#serving-it-over-http). |

These options of `gravitywell` itself go before `mcp`, and choose the Pi-holes for every subcommand:

| Option | What it does |
|---|---|
| `--config DIR` | Reads the saved Pi-holes from `DIR`. |
| `--env` | Uses the Pi-holes [the environment](#serving-the-pi-hole-the-environment-names) names. Not with `--config`. |
| `--env-file FILE` | Like `--env`, reading the variables from a `.env` file. |

`python -m gravitywell mcp` runs the same command.

## What the model is told

The server's instructions tell the model:

- **Where to start:** `insights_check_health` for health, and `padd_summary` for activity.
- **Which tool answers what:** `insights_explain_domain` and `insights_explain_client` for their questions.
- **That times are in UTC.**
- **With a secondary:** to use `insights_combined_stats` for the network, to change blocking on both with `dns_set_blocking_on_both`, and to make changes through the primary, then sync when asked.

A tool that fails returns an error the model can act on, such as the setting to turn on after a `403`. Errors never hold the session or the password.

The server logs in on the first tool call, reuses the session, and logs out when it stops.

## Building your own server

To add tools of your own, or serve it your way, build the same server with `create_server()`:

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

It takes an `AsyncPiHole`, and the same choices as the command:

- **`areas`:** the areas to serve.
- **`access`:** an `Access`, or its value, such as `"write"`. `Access.READ` is the default.
- **`secondary=`:** another `AsyncPiHole`, to add the two-Pi-hole tools.

An unknown area or access level raises a `ValueError` that lists them. The server closes the clients, logging out, when it stops.
