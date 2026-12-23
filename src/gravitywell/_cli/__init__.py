"""The `gravitywell` command, and `python -m gravitywell`.

The root command decides where the Pi-holes come from, once, for every
subcommand: the saved files, in the folder `--config` names or the default
one, or with `--env` or `--env-file`, those the environment names.

`import gravitywell` never imports this package, so the library doesn't load
click.
"""

from pathlib import Path
from typing import Any

import click

from gravitywell._cli.errors import PiHoleGroup
from gravitywell._cli.mcp import mcp_command
from gravitywell._cli.pi_holes import PiHoles, Source
from gravitywell._cli.replicate import replicate_command
from gravitywell._cli.setup import setup_command
from gravitywell._cli.trust import trust_command

CONTEXT: dict[str, Any] = {"help_option_names": ["-h", "--help"], "max_content_width": 100}


@click.group(cls=PiHoleGroup, context_settings=CONTEXT)
@click.option(
    "--config",
    type=click.Path(file_okay=False, path_type=Path),
    metavar="DIR",
    help="The folder that holds the saved Pi-holes' config.toml and credentials.toml, rather than "
    "~/.config/gravitywell.",
)
@click.option(
    "--env",
    is_flag=True,
    help=(
        "Use the Pi-hole PIHOLE_URL names, with PIHOLE_PASSWORD, and PIHOLE_KEY_PIN or PIHOLE_VERIFY, rather than the "
        "saved ones. The same variables with PIHOLE_SECONDARY_ name a secondary."
    ),
)
@click.option(
    "--env-file",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help="Like --env, but read the variables from a .env file. Variables already set win.",
)
@click.pass_context
def cli(ctx: click.Context, config: Path | None, env: bool, env_file: Path | None) -> None:
    """gravitywell, a third-party client for the Pi-hole v6 REST API."""
    ctx.obj = PiHoles(Source(config, env, env_file))


cli.add_command(setup_command)
cli.add_command(trust_command)
cli.add_command(replicate_command)
cli.add_command(mcp_command)
