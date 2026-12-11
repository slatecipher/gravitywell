"""`gravitywell mcp`, which serves the AI tools over MCP.

It imports `gravitywell.mcp`, and so FastMCP, only when it runs, so the rest of
the command works without the `mcp` extra.
"""

import ipaddress
import os
import ssl
from pathlib import Path
from typing import Literal

import click
from click.core import ParameterSource
from dotenv import load_dotenv

from gravitywell._cli.shared import async_pi_hole, load_saved
from gravitywell._config import is_valid_url, ssl_context
from gravitywell.config import PiHoleConfig, PiHoleConfigs, load_configs

# The values of `gravitywell.mcp.Access`, which this module can't import until
# it runs. Click 8.1 can't make choices of an enum's.
ACCESS_LEVELS = ("read", "write", "destructive")
# Where `--http` serves, without an address or a part of one.
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
_BAD_ADDRESS = "Give [HOST][:PORT], such as 127.0.0.1:8000, 127.0.0.1, :8000, 8000 or [::1]:8000."
_NOTHING_SAVED = "No Pi-hole is saved: save one with `gravitywell setup`, or serve the one PIHOLE_URL names with --env."
_NO_SECONDARY = "No secondary is saved: save one with `gravitywell setup`."
_NO_EXTRA = 'gravitywell mcp needs the mcp extra: pip install "gravitywell[mcp]".'
_HTTP_WARNING = (
    "gravitywell mcp: warning: the HTTP transport has no authentication. Anyone who can reach {host}:{port} can use "
    "the Pi-hole with this server's tools."
)


def _areas(ctx: click.Context, param: click.Parameter, value: str | None) -> list[str] | None:
    if value is None:
        return None
    return [area.strip() for area in value.split(",") if area.strip()]


def _address(ctx: click.Context, param: click.Parameter, value: str | None) -> tuple[str, int] | None:
    """Read `--http`'s address: `HOST:PORT`, or either part alone.

    The part left out is `127.0.0.1` or `8000`, and digits alone are a port.
    An IPv6 address comes in brackets, as in a URL: `[::1]:8000`. Without
    them, its colons would read as a port's.
    """
    if value is None:
        return None
    if value.isdigit():
        host, port = "", value
    elif value.startswith("["):
        address, bracket, rest = value[1:].partition("]")
        if not bracket or not _is_ipv6(address) or rest == ":" or (rest and not rest.startswith(":")):
            raise click.BadParameter(_BAD_ADDRESS)
        host, port = address, rest.removeprefix(":")
    elif value.count(":") > 1:
        raise click.BadParameter("Put an IPv6 address in brackets, such as [::1] or [::1]:8000.")
    else:
        host, colon, port = value.partition(":")
        if not value or (colon and not port):
            raise click.BadParameter(_BAD_ADDRESS)
    if port and not _is_port(port):
        raise click.BadParameter(_BAD_ADDRESS)
    return host or DEFAULT_HOST, int(port) if port else DEFAULT_PORT


def _is_port(value: str) -> bool:
    """Whether `value` is a TCP port: a number from 1 to 65535."""
    return value.isdigit() and 1 <= int(value) <= 65535


def _is_ipv6(host: str) -> bool:
    try:
        ipaddress.IPv6Address(host)
    except ValueError:
        return False
    return True


def _is_loopback(host: str) -> bool:
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host == "localhost"


def _verify(value: str) -> ssl.SSLContext | bool:
    """Read `PIHOLE_VERIFY`: `true`, `false`, or a CA file to check against."""
    if value.lower() in ("", "1", "true", "yes"):
        return True
    if value.lower() in ("0", "false", "no"):
        return False
    try:
        return ssl_context(Path(value).expanduser())
    except ValueError as error:
        raise click.UsageError(f"PIHOLE_VERIFY: {error}") from error
    except OSError as error:
        raise click.UsageError(f"PIHOLE_VERIFY: can't read {error.filename}: {error.strerror}.") from error


def _from_environment() -> PiHoleConfig:
    """Read the Pi-hole `PIHOLE_URL` names, and its password and CA check."""
    url = os.environ.get("PIHOLE_URL")
    if url is None:
        raise click.UsageError("Set PIHOLE_URL to the Pi-hole's URL, such as http://pi.hole.")
    if not is_valid_url(url):
        raise click.UsageError("PIHOLE_URL must be an http:// or https:// URL, such as http://pi.hole.")
    password = os.environ.get("PIHOLE_PASSWORD")
    if password is None:
        raise click.UsageError("Set PIHOLE_PASSWORD to the Pi-hole's application password.")
    return PiHoleConfig(url, password, _verify(os.environ.get("PIHOLE_VERIFY", "")))


def _validate_env_options(from_env: bool, env_file: str | None) -> None:
    """Raise `UsageError` if --pihole comes with --env or --env-file."""
    given_pihole = click.get_current_context().get_parameter_source("pihole") is ParameterSource.COMMANDLINE
    if given_pihole and (from_env or env_file is not None):
        given = "--env-file" if env_file is not None else "--env"
        raise click.UsageError(f"--pihole serves a saved Pi-hole: leave out {given}.")


def _load(from_env: bool, env_file: str | None) -> PiHoleConfigs:
    """Load the Pi-hole the environment names, or else the saved ones."""
    if env_file is not None:
        # Values as written, without `${...}` expansion, so a password
        # with a `$` in it stays intact. Variables already set win.
        load_dotenv(env_file, override=False, interpolate=False)
    if from_env or env_file is not None:
        return PiHoleConfigs(_from_environment(), None)
    return load_saved(load_configs, _NOTHING_SAVED)


@click.command(name="mcp")
@click.option(
    "--pihole",
    type=click.Choice(["primary", "secondary"]),
    default="primary",
    show_default=True,
    help="The saved Pi-hole to serve. The primary can replicate onto a saved secondary.",
)
@click.option(
    "--env",
    "from_env",
    is_flag=True,
    help="Serve the Pi-hole PIHOLE_URL names, with PIHOLE_PASSWORD and PIHOLE_VERIFY, rather than a saved one.",
)
@click.option(
    "--env-file",
    type=click.Path(exists=True, dir_okay=False),
    help="Like --env, but read the variables from a .env file. Variables already set win.",
)
@click.option(
    "--access",
    type=click.Choice(ACCESS_LEVELS),
    default="read",
    show_default=True,
    help="What the tools may do: read changes nothing, write also adds, such as rules and lists, and destructive "
    "allows every tool, including those that delete, overwrite or restart, and replicate_to_secondary.",
)
@click.option(
    "--areas", callback=_areas, help="Comma-separated API areas to serve, such as stats,queries,dns. All by default."
)
@click.option(
    "--http",
    "address",
    is_flag=False,
    flag_value=f"{DEFAULT_HOST}:{DEFAULT_PORT}",
    callback=_address,
    metavar="[HOST][:PORT]",
    help=f"Serve over HTTP rather than stdio, at {DEFAULT_HOST}:{DEFAULT_PORT} or the part of it given, such as "
    "9000 or 0.0.0.0:9000. It has no authentication.",
)
def mcp_command(
    pihole: Literal["primary", "secondary"],
    from_env: bool,
    env_file: str | None,
    access: Literal["read", "write", "destructive"],
    areas: list[str] | None,
    address: tuple[str, int] | None,
) -> None:
    """Serve gravitywell's AI tools for a Pi-hole over MCP.

    It serves the saved primary, or the saved Pi-hole --pihole names, or with
    --env, the one PIHOLE_URL names, with PIHOLE_PASSWORD, an application
    password: the password is never an option, to keep it out of process
    listings. It serves only read-only tools unless --access allows more.
    Serving the saved primary with --access destructive, it adds
    replicate_to_secondary when a secondary is saved. It needs the mcp extra.
    """
    try:
        from gravitywell.mcp import Access, create_server  # noqa: PLC0415 - FastMCP only when the server runs.
    except ModuleNotFoundError as error:
        if (error.name or "").startswith("gravitywell"):
            raise
        raise click.ClickException(_NO_EXTRA) from error
    _validate_env_options(from_env, env_file)
    pi_holes = _load(from_env, env_file)

    configs: dict[Literal["primary", "secondary"], PiHoleConfig | None] = {
        "primary": pi_holes.primary,
        "secondary": pi_holes.secondary,
    }
    served = configs[pihole]
    if served is None:
        raise click.UsageError(_NO_SECONDARY)
    # The secondary served alone has no Pi-hole to replicate onto.
    replica = None if pihole == "secondary" else configs["secondary"]

    api = async_pi_hole(served)
    secondary = None if replica is None else async_pi_hole(replica)
    try:
        server = create_server(api, secondary=secondary, areas=areas, access=Access(access))
    except ValueError as error:
        raise click.BadParameter(str(error), param_hint="--areas") from error

    if address is None:
        server.run(transport="stdio", show_banner=False)
        return
    host, port = address
    if not _is_loopback(host):
        click.echo(_HTTP_WARNING.format(host=host, port=port), err=True)
    server.run(transport="http", host=host, port=port, show_banner=False)
