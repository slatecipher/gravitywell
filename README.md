<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/logo-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/logo-light.svg">
    <img alt="gravitywell" src="https://raw.githubusercontent.com/slatecipher/gravitywell/mainline/docs/assets/logo-light.svg" width="600">
  </picture>
</h1>

<p align="center">
  <em>A third-party MCP server and typed Python client for Pi-hole v6.</em>
</p>

<p align="center">
  <a href="https://pypi.org/project/gravitywell/"><img src="https://img.shields.io/pypi/v/gravitywell" alt="PyPI"></a>
  <a href="https://pypi.org/project/gravitywell/"><img src="https://img.shields.io/pypi/pyversions/gravitywell" alt="Python versions"></a>
  <a href="https://github.com/slatecipher/gravitywell/actions/workflows/ci.yml"><img src="https://github.com/slatecipher/gravitywell/actions/workflows/ci.yml/badge.svg?branch=mainline" alt="CI"></a>
  <a href="https://glama.ai/mcp/servers/slatecipher/gravitywell"><img src="https://glama.ai/mcp/servers/slatecipher/gravitywell/badges/score.svg" alt="Glama score"></a>
  <a href="https://github.com/slatecipher/gravitywell/blob/mainline/LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="License: MIT"></a>
</p>

## Overview

gravitywell connects Claude, other MCP clients and your own Python code to [Pi-hole](https://pi-hole.net) v6:

- **AI agents** get an MCP server that explains why a site is blocked, checks the Pi-hole's health and reads its statistics, read-only unless you allow more. See [Use it from Claude](#use-it-from-claude).
- **Developers** get the REST API as typed methods, sync and async, that return Pydantic models. The client handles the session, so you get straight to work: pause blocking for five minutes, add an allow rule, or read one device's blocked queries. See [Use it from Python](#use-it-from-python).

The MCP server is built from the Python client's own methods, and each tool has a description written for a model.

## Use it from Claude

Once it's set up, ask Claude, or another MCP client:

- "Why is this site blocked?"
- "Is my Pi-hole healthy?"
- "Which device is making all these queries?"

It logs in with an [application password](https://github.com/slatecipher/gravitywell/blob/mainline/docs/connecting.md#using-an-application-password), which you create in the Pi-hole's web interface.

### Claude Desktop

Download `gravitywell-mcp.mcpb` from the [latest release](https://github.com/slatecipher/gravitywell/releases/latest) and open it. It asks for your Pi-hole's address and the application password, and a second Pi-hole's if you run two.

### Claude Code

Save your Pi-hole, then add the server:

```bash
uvx gravitywell setup
claude mcp add --scope user pihole -- uvx gravitywell-mcp@latest
```

`uvx` comes with [uv](https://docs.astral.sh/uv/getting-started/installation/), and runs gravitywell without installing it.

### Other MCP clients

Save your Pi-hole with `uvx gravitywell setup`, then add the server to your client's configuration. Many clients take this form:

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

To pass the address and password as variables instead, see [Serving the Pi-hole the environment names](https://github.com/slatecipher/gravitywell/blob/mainline/docs/mcp.md#serving-the-pi-hole-the-environment-names).

### Allow changes

The server is read-only until you allow more. Add `--access` after `gravitywell-mcp@latest`, such as `--access write`. Claude Desktop's form has a field for it.

| Value | What the tools may do |
|---|---|
| `read`, the default | Change nothing. |
| `write` | Also add, such as an allow rule. |
| `destructive` | Everything, such as pausing blocking or deleting a rule. |

To serve only some of the tools, see [Serving fewer tools](https://github.com/slatecipher/gravitywell/blob/mainline/docs/mcp.md#serving-fewer-tools).

### Two Pi-holes

With a second Pi-hole saved, Claude can combine both Pi-holes' statistics. With `destructive` access, it can also pause blocking on both, and copy the first's rules and settings to the second. See [Serving two Pi-holes](https://github.com/slatecipher/gravitywell/blob/mainline/docs/mcp.md#serving-two-pi-holes).

### On a server

To serve every computer on your network from one machine, run `gravitywell-mcp` behind an MCP gateway that checks a token. See [Serving it to your network](https://github.com/slatecipher/gravitywell/blob/mainline/docs/mcp.md#serving-it-to-your-network).

## Use it from Python

### Install

```bash
pip install gravitywell
```

For the MCP server, install the `mcp` extra:

```bash
pip install "gravitywell[mcp]"
```

Using an AI coding assistant? Point it at [llms.txt](https://github.com/slatecipher/gravitywell/blob/mainline/llms.txt), a short guide to gravitywell for models, or [llms-full.txt](https://github.com/slatecipher/gravitywell/blob/mainline/llms-full.txt), the whole guide in one file.

### Quickstart

First, create an application password in the Pi-hole's web interface, under **Settings › Web interface / API**. Then save your Pi-hole once:

```bash
gravitywell setup
```

It asks for the Pi-hole's URL and that password, and logs in to check them. Then load it in your code:

<!-- docs_src/readme/quickstart.py -->
```python
from gravitywell import PiHole, PiHoleAuth
from gravitywell.config import load_config

config = load_config().primary  # the Pi-hole `gravitywell setup` saved
auth = PiHoleAuth(config.password)  # an application password

with PiHole(config.url, auth=auth, verify=config.verify) as api:
    summary = api.stats.summary()  # GET /api/stats/summary -> SummaryResponse
    print(f"{summary.queries.percent_blocked:.1f}% of queries blocked in the last 24 hours")

    api.dns.set_blocking(False, timer=300)  # pause blocking for five minutes

    # Why is it blocked? The rules, lists and recent queries, in one call.
    why = api.insights.explain_domain("ads.example.com")
    for rule in why.rules:
        print(f"{rule.type} rule ({rule.kind}): {rule.domain}")
```

The client logs in on its first request, and logs out when the `with` block ends. You can also pass the URL and password yourself, or set environment variables: see [the three ways](https://github.com/slatecipher/gravitywell/blob/mainline/docs/connecting.md#choosing-how-to-give-gravitywell-your-pi-holes). For async code, use [`AsyncPiHole`](https://github.com/slatecipher/gravitywell/blob/mainline/docs/async.md).

## Features

- **An MCP server.** `gravitywell mcp` serves the tools you choose, on your machine or [to your network](https://github.com/slatecipher/gravitywell/blob/mainline/docs/mcp.md#serving-it-to-your-network).
- **AI tools.** Each method is a tool, with safety hints and errors a model can act on. See [AI tools](https://github.com/slatecipher/gravitywell/blob/mainline/docs/ai-tools.md).
- **Answers in one call.** The insights tools explain why a domain is blocked, who a device is, and what's wrong with the Pi-hole.
- **The whole API.** Blocking, rules, lists, groups, statistics, the query log, settings, DHCP, logs, actions and backups. See the [API reference](https://github.com/slatecipher/gravitywell/blob/mainline/docs/reference.md).
- **Typed throughout.** Pydantic v2 models for every answer, and times as `datetime`s in UTC. The package passes pyright's strict mode.
- **Sessions handled.** One login per client, renewed when it expires, and logged out on close. See [Keeping one client for an app](https://github.com/slatecipher/gravitywell/blob/mainline/docs/connecting.md#keeping-one-client-for-an-app).
- **Sync and async.** `PiHole` and `AsyncPiHole` have the same methods.
- **Two Pi-holes.** `combine_stats()` combines their statistics, and `replicate()` copies a primary to a secondary. See [Copying a primary to a secondary](https://github.com/slatecipher/gravitywell/blob/mainline/docs/connecting.md#copying-a-primary-to-a-secondary).
- **Pinned HTTPS.** `gravitywell trust` pins a Pi-hole's own certificate by its key. See [Connecting over HTTPS](https://github.com/slatecipher/gravitywell/blob/mainline/docs/connecting.md#connecting-over-https).
- **Guard rails.** It won't delete the Default group, change settings that could lock you out, or hand a model the session.

## Guide

The [guide](https://github.com/slatecipher/gravitywell/blob/mainline/docs/README.md) has a page per task, from connecting to serving AI tools.

## Compatibility

gravitywell supports Pi-hole v6, on Python 3.12 and newer. It was modeled on, and tested against, Pi-hole core v6.7, web v6.6.2 and FTL v6.9.1, which `gravitywell.PIHOLE_VERSIONS` records. [Pi-hole compatibility](https://github.com/slatecipher/gravitywell/blob/mainline/docs/compatibility.md) covers newer releases, and what gravitywell leaves out.

## Project status

gravitywell is pre-1.0, so its API may change between minor versions. The [changelog](https://github.com/slatecipher/gravitywell/blob/mainline/CHANGELOG.md) lists each change. It's maintained in spare time. Issues and pull requests are welcome, and [CONTRIBUTING.md](https://github.com/slatecipher/gravitywell/blob/mainline/CONTRIBUTING.md) explains how to set up and check a change.

## Acknowledgments

gravitywell is built on [ClientX](https://github.com/slatecipher/ClientX), [httpx2](https://pypi.org/project/httpx2/) and [Pydantic](https://docs.pydantic.dev), and its MCP server on [FastMCP](https://gofastmcp.com).

gravitywell is an independent, third-party project. It isn't made, endorsed or supported by the Pi-hole project, and uses the name "Pi-hole" only to say what it works with. Pi-hole® is a registered trademark of Pi-hole LLC.

## License

gravitywell is released under the [MIT License](https://github.com/slatecipher/gravitywell/blob/mainline/LICENSE).
