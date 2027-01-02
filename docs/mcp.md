# MCP server

`gravitywell mcp` serves gravitywell's [AI tools](ai-tools.md) over the [Model Context Protocol](https://modelcontextprotocol.io). Claude Code, Claude Desktop and other MCP clients can then check on and manage a Pi-hole. Ask "why is this site blocked?" or "is my Pi-hole healthy?", and the model calls the tools that answer it.

It serves read-only tools unless you allow more. It runs on your own machine, launched by the app, or [on a server for your network](#serving-it-to-your-network).

## Installing it

The quickest way is the `gravitywell-mcp` package, which [uv](https://docs.astral.sh/uv/) runs without installing it first:

```bash
uvx gravitywell-mcp@latest
```

It's `gravitywell mcp` under a name of its own, and takes the [same options](#command-options). For Claude Desktop, there's a [one-click bundle](#adding-it-to-claude-desktop).

If you have gravitywell installed already, the server is in its `mcp` extra:

```bash
pip install "gravitywell[mcp]"
```

Then run `gravitywell mcp`.

## Choosing the Pi-holes to serve

The server gets your Pi-holes from one of two places:

- **Saved files, the default:** run `gravitywell setup` once. Simplest on your own computer. See [Serving a saved Pi-hole](#serving-a-saved-pi-hole).
- **Environment variables, with `--env`:** for a container, a secret manager or an app's settings. See [Serving the Pi-hole the environment names](#serving-the-pi-hole-the-environment-names).

It uses one or the other, never both, so one Pi-hole's password never goes to another's URL. The password is never an option, since it would show in process listings.

## Serving a saved Pi-hole

To give the server your Pi-hole, save it once with `gravitywell setup`. It needs no extra:

```bash
uvx gravitywell setup
```

It asks for the URL and an [application password](connecting.md#using-an-application-password), and logs in to check them. `gravitywell mcp` then serves it.

With several saved, it serves the first in the file. To serve another on its own, run `gravitywell mcp --pihole garage`, with its name. To keep the saved Pi-holes elsewhere, see [Saving them elsewhere](connecting.md#saving-them-elsewhere).

## Serving the Pi-hole the environment names

To serve a Pi-hole from environment variables, set `PIHOLE_URL` and `PIHOLE_PASSWORD`, and put `--env` before the subcommand:

```bash
gravitywell --env mcp
```

[Using environment variables](connecting.md#using-environment-variables) lists every variable, and shows how to read them from a `.env` file.

### With `gravitywell-mcp`

`gravitywell-mcp` needs no `--env`: it uses the environment's Pi-holes when a URL or password is set there, and the saved ones otherwise. It also reads `GRAVITYWELL_ACCESS`, the [access level](#choosing-what-the-tools-may-do), which `--access` overrides.

## Serving several Pi-holes

With more than one Pi-hole saved, or [a second named by the environment](connecting.md#naming-a-secondary), the server adds `insights_combined_stats`. It [combines](statistics.md#combining-several-pi-holes-statistics) every Pi-hole's statistics, so a model asked how much the network blocked doesn't answer from one Pi-hole's share. It's read-only.

With `--access destructive`, it also adds `dns_set_blocking_on_all`, which turns blocking on or off on every Pi-hole at once, such as to [pause it](blocking.md#pausing-every-pi-hole) for the network, or for one client or group. If one doesn't answer, or doesn't know the client, it still changes the others, and says which failed.

Its other tools see the first Pi-hole only. With `--pihole`, the server leaves these two tools out.

To keep their rules, lists and settings the same, put them in [a cluster](clusters.md).

## Adding it to Claude Code

To use it in every project, add it with `claude mcp add`:

```bash
claude mcp add --scope user pihole -- uvx gravitywell-mcp@latest
```

To change blocking on every Pi-hole, add `--access destructive`. To manage another Pi-hole on its own, add a second server, such as `pihole-garage`, with `--pihole garage`.

## Adding it to Claude Desktop

To set it up without a terminal, download `gravitywell-mcp.mcpb` from the [latest release](https://github.com/slatecipher/gravitywell/releases/latest) and open it. Claude Desktop asks for the Pi-hole's address, an [application password](connecting.md#using-an-application-password) and the [access level](#choosing-what-the-tools-may-do). It has optional fields for a [second Pi-hole](#serving-several-pi-holes).

To use the saved Pi-holes instead, or to add it to a project's `.mcp.json` in Claude Code, add the server to `mcpServers`:

```json
{
  "mcpServers": {
    "pihole": {
      "command": "uvx",
      "args": ["gravitywell-mcp@latest"]
    }
  }
}
```

Claude Desktop opens its configuration file from **Settings › Developer › Edit Config**.

Other MCP clients run `uvx gravitywell-mcp@latest` too. It speaks MCP over stdio by default, or [over HTTP](#serving-it-over-http).

> [!NOTE]
> The tools are chosen when the server starts. Restart the app, or reconnect the server, after changing its options.

## Updating it

With `gravitywell-mcp@latest`, restart the app or reconnect the server. `uvx` checks PyPI for a new version each time the server starts.

To choose when to update, name a version instead, such as `gravitywell-mcp@0.12.0`. Without either, `uvx` keeps using the version it first downloaded.

For the Claude Desktop bundle, download `gravitywell-mcp.mcpb` from the [latest release](https://github.com/slatecipher/gravitywell/releases/latest) again and open it.

If you installed it with pip, upgrade it there:

```bash
pip install --upgrade "gravitywell[mcp]"
```

The [changelog](../CHANGELOG.md) lists what each release changes.

> [!NOTE]
> With `@latest`, the server doesn't start while PyPI can't be reached, such as when the Pi-hole that answers your DNS is down. A named version starts without PyPI once it's downloaded.

## Serving it to your network

To serve the tools to every computer on your network from one machine, such as a home server, run gravitywell behind an MCP gateway. The gateway launches the server and checks each client's token, which gravitywell doesn't do itself.

For example, [MCPHub](https://github.com/samanhappy/mcphub) takes this in its `mcp_settings.json`:

```json
{
  "mcpServers": {
    "pihole": {
      "command": "uvx",
      "args": ["gravitywell-mcp@latest"],
      "env": {
        "PIHOLE_URL": "http://192.168.1.2",
        "PIHOLE_PASSWORD": "${PIHOLE_PASSWORD}"
      }
    }
  }
}
```

It fills in `${PIHOLE_PASSWORD}` from its own environment, which keeps the password out of the file. Clients then connect to the gateway's address for the server, such as `http://192.168.1.10:3000/mcp/pihole`, with a bearer token.

> [!WARNING]
> Anyone with the gateway's token can use every tool it serves. Keep its authentication on, and serve only the [access level](#choosing-what-the-tools-may-do) you need.

## Choosing what the tools may do

`--access` sets what the tools may do. Each level includes the ones before it:

| `--access` | Tools served |
|---|---|
| `read`, the default | The read-only tools, which change nothing. |
| `write` | Also the tools that only add, such as `domains_add`. |
| `destructive` | Every tool, such as `domains_delete`, `dns_set_blocking` and `action_restart_dns`. |

Start read-only, and allow more when you need it. Most MCP clients also ask you before they run a tool.

With an application password, [`app_sudo`](connecting.md#turning-on-app_sudo) is a second guard. With it off, no tool can change settings or sessions.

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

Keep `insights` in any set: the server's instructions point the model to it first. Sets combine, so add `logs` to monitoring when you're troubleshooting.

### Every area

| Area | Tools |
|---|---|
| `action` | Gravity updates, restarting FTL, flushing the query log or the network table. |
| `clients` | The clients the Pi-hole recognizes, and their groups. |
| `cluster` | The state of the cluster the Pi-hole is in, and the clusters on its network. |
| `config` | Local DNS and CNAME records, upstream servers, reverse servers, static leases, other settings. |
| `dhcp` | The DHCP server's leases. |
| `dns` | The blocking status, and switching it, and `dns_set_blocking_on_all` with several Pi-holes. |
| `domains` | Allow and deny rules. |
| `groups` | Groups of clients. |
| `history` | Query counts over time. |
| `info` | Versions, resources, sensors, FTL's state, diagnosis messages. |
| `insights` | The tools that answer in one call, and `insights_combined_stats` with several Pi-holes. |
| `lists` | Blocklists and allowlists. |
| `logs` | The DNS resolver's, FTL's and the web server's logs. |
| `network` | The devices the Pi-hole has seen, and its machine's interfaces and routes. |
| `padd` | The Pi-hole's state in one call, as PADD shows it. |
| `queries` | The query log, and values to filter it by. |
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
> The HTTP transport has no authentication: anyone who can reach its address can use the Pi-hole through it. Keep it on `127.0.0.1`, or put it behind a [gateway](#serving-it-to-your-network) or proxy that checks a token.

## Command options

| Option | Default | What it does |
|---|---|---|
| `--pihole NAME` | the first, with the [tools for all](#serving-several-pi-holes) | The one Pi-hole to serve, [saved](#serving-a-saved-pi-hole), or `primary` or `secondary` from the environment. |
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
- **With several Pi-holes:** their names, to use `insights_combined_stats` for the network, and to change blocking on all of them with `dns_set_blocking_on_all`.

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
- **`others=`:** the network's other Pi-holes, to add the [tools for all](#serving-several-pi-holes).

An unknown area or access level raises a `ValueError` that lists them. The server closes the clients, logging out, when it stops.

### Giving it several Pi-holes

To serve every saved Pi-hole, make a client for each, with its `name`. The model sees those names:

<!-- docs_src/mcp/several.py -->
```python
from gravitywell import AsyncPiHole, PiHoleAuth
from gravitywell.config import load_config
from gravitywell.mcp import create_server

api, *others = [
    AsyncPiHole(
        config.url, auth=PiHoleAuth(config.password), name=config.name, verify=config.verify
    )
    for config in load_config()
]
server = create_server(api, others=others)

if __name__ == "__main__":
    server.run()
```

Without a `name`, a client is called by its host. Two with the same name raise a `ValueError`, as the model couldn't tell them apart.
