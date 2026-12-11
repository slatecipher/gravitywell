"""The `gravitywell` command, and `python -m gravitywell`.

- `gravitywell setup` saves a primary Pi-hole, and optionally a secondary.
- `gravitywell replicate` copies the saved primary's rules, lists and settings
  to the saved secondary.
- `gravitywell mcp` serves the AI tools over MCP, with the `mcp` extra.
- `gravitywell token` manages the tokens `gravitywell mcp --http` accepts.

`import gravitywell` never imports this package, so the library doesn't load
click, and `gravitywell mcp` imports `gravitywell.mcp` only when it runs.
"""

import click

from gravitywell._cli.mcp import mcp_command
from gravitywell._cli.replicate import replicate_command
from gravitywell._cli.setup import setup_command
from gravitywell._cli.shared import CONTEXT
from gravitywell._cli.tokens import token_command


@click.group(context_settings=CONTEXT)
def cli() -> None:
    """gravitywell, a third-party client for the Pi-hole v6 REST API."""


cli.add_command(setup_command)
cli.add_command(replicate_command)
cli.add_command(mcp_command)
cli.add_command(token_command)
