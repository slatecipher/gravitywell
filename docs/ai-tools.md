# AI tools

Each of gravitywell's methods is also a tool a model can call, through [ClientX](https://github.com/slatecipher/ClientX/blob/mainline/docs/tools.md). Each comes with a description written for a model, JSON Schemas, safety hints, and errors a model can act on.

[`gravitywell mcp`](mcp.md) serves these tools to Claude and other MCP clients. This page is for using them in an agent of your own.

## Listing the tools

To get a client's tools, pass it to `list_tools()`:

<!-- docs_src/ai_tools/list_tools.py -->
```python
import os

from clientx.tools import list_tools
from gravitywell import PiHole, PiHoleAuth

# Creating a client doesn't connect: the tools log in on their first call.
api = PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"]))

tools = [tool for tool in list_tools(api) if tool.read_only]
for tool in tools:
    print(f"{tool.name}: {tool.description.splitlines()[0]}")
# insights_explain_domain: Explain what the Pi-hole does with a domain, and why, in one call.
# insights_explain_client: Explain who a client is, which groups it's in, and what it asked for.
# insights_check_health: Check the Pi-hole's health in one call, and list what's wrong.
# ...
```

The tools log in on their first call. Each `Tool` has:

| Attribute | What it holds |
|---|---|
| `name` | The area and method, such as `stats_summary`. |
| `description` | What it does, when to use it, and what to expect. |
| `input_schema`, `output_schema` | JSON Schemas of the arguments and the result, each field described. |
| `read_only`, `destructive`, `idempotent` | What a call changes: see [Safety hints](#safety-hints). |
| `tags` | The tool's area, such as `("stats",)`. |
| `call(arguments)`, `acall(arguments)` | Calls the tool, sync or async. |

The [insights tools](#insights-tools) come first.

## Safety hints

Each tool says how much it can change, in [MCP's terms](https://modelcontextprotocol.io/specification/2025-06-18/server/tools):

- **Read-only (`read_only`):** every tool that only reads, such as `stats_summary`.
- **Write (no hint):** the tools that only add, and delete or overwrite nothing.
  - Tools: `domains_add`, `lists_add`, `groups_add`, `clients_add`, and the `config_add_` tools.
- **Destructive (`destructive`):** everything else, such as `dns_set_blocking`, `config_update` and every action.

A restart, a flush or an overwrite counts as destructive, though it deletes no data. MCP calls a tool non-destructive only when it purely adds.

`idempotent` marks the tools that change nothing more when called again with the same arguments, such as `dns_set_blocking`.

### Choosing tools for a model

To hand a model only what it needs, choose tools by hint and by area:

<!-- docs_src/ai_tools/choose.py -->
```python
import os

from clientx.tools import list_tools
from gravitywell import PiHole, PiHoleAuth

api = PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"]))

areas = {"insights", "stats", "queries"}
tools = [tool for tool in list_tools(api) if tool.read_only and tool.tags[0] in areas]
```

## Insights tools

Some questions take several endpoints, and knowing how Pi-hole decides. The insights tools answer them in one call:

| Tool | What it answers |
|---|---|
| `insights_explain_domain(domain, recent=10)` | Why the Pi-hole blocks or allows a domain. See [Finding out why a domain is blocked](blocking.md#finding-out-why-a-domain-is-blocked). |
| `insights_explain_client(address, recent=10)` | Who a device is, and which rules apply to it. |
| `insights_check_health()` | What's wrong with the Pi-hole, the most urgent first. See [Checking the Pi-hole's health](maintenance.md#checking-the-pi-holes-health). |

A model would otherwise make four or five calls for each, and need to know the order Pi-hole matches rules in. In Python, call them as `api.insights.explain_domain()`.

## Calling tools

To run the tool a model chose, call it with the model's arguments. Here with Anthropic's Messages API:

<!-- docs_src/ai_tools/provider.py -->
```python
import json
import os
from typing import Any

from clientx.tools import ToolError, list_tools
from gravitywell import PiHole, PiHoleAuth

api = PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"]))
tools = {tool.name: tool for tool in list_tools(api) if tool.read_only or "dns" in tool.tags}

# Anthropic's Messages API takes these as `tools=`.
# Other providers take the same three fields, wrapped their own way.
definitions = [
    {"name": tool.name, "description": tool.description, "input_schema": tool.input_schema}
    for tool in tools.values()
]


def run_tool(name: str, arguments: dict[str, Any]) -> tuple[str, bool]:
    """Run the tool a model asked for: its result as JSON, and whether it failed."""
    try:
        return json.dumps(tools[name].call(arguments)), False
    except ToolError as error:
        return str(error), True  # what went wrong, for the model: never the session or the password


print(run_tool("dns_blocking", {}))
```

`call()` checks the arguments, sends the request, and returns JSON-ready data. A failure raises `ToolError`, whose message is for the model:

- **A wrong argument:** each one, and why.
- **A refused call:** gravitywell's reason.
- **The Pi-hole's error:** its message, with the method and path.

It never holds the Pi-hole's address, the session or the password.

Other providers take the same three fields, wrapped their own way. OpenAI's Responses API takes `parameters` for the schema, with `"type": "function"`. ClientX's [AI tools guide](https://github.com/slatecipher/ClientX/blob/mainline/docs/tools.md) covers other formats.

## What stays out of a model's reach

gravitywell keeps the riskiest parts of the Pi-hole's API away from models, whatever tools you hand them:

- **Credentials.** No tool returns a session ID or a password hash: gravitywell doesn't wrap the endpoints that do, and logs show `<redacted>`.
- **Backups.** A backup holds the password hashes, and a restore overwrites everything, so they're Python methods, not tools.
- **Settings that could lock you out,** such as the web server's and the passwords. See [Changing other settings](settings.md#changing-other-settings).
- **The Default group.** gravitywell refuses to delete it, since Pi-hole would re-create it empty.

`app_sudo` is a second guard. With an application password and `app_sudo` off, a model can't change settings or sessions, even with those tools.
