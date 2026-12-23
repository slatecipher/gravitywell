"""`gravitywell mcp`, which serves the AI tools over MCP.

It imports `gravitywell.mcp`, and so FastMCP, only when it runs, so the rest of
the command works without the `mcp` extra.
"""

import ipaddress
from typing import Literal

import click

from gravitywell._cli.pi_holes import PiHoles, pass_pi_holes

# The values of `gravitywell.mcp.Access`, which this module can't import until
# it runs. Click 8.1 can't make choices of an enum's.
ACCESS_LEVELS = ("read", "write", "destructive")
# Where `--http` serves, without an address or a part of one.
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
_BAD_ADDRESS = "Give [HOST][:PORT], such as 127.0.0.1:8000, 127.0.0.1, :8000, 8000 or [::1]:8000."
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


@click.command(name="mcp")
@click.option(
    "--pihole",
    type=click.Choice(["primary", "secondary"]),
    default="primary",
    show_default=True,
    help="The Pi-hole to serve. The primary can replicate onto a secondary.",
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
@pass_pi_holes
def mcp_command(
    pi_holes: PiHoles,
    pihole: Literal["primary", "secondary"],
    access: Literal["read", "write", "destructive"],
    areas: list[str] | None,
    address: tuple[str, int] | None,
) -> None:
    """Serve gravitywell's AI tools for a Pi-hole over MCP.

    It serves the saved primary, or the saved Pi-hole --pihole names, or with
    gravitywell --env, the one PIHOLE_URL names, with PIHOLE_PASSWORD, an
    application password: the password is never an option, to keep it out of
    process listings. It serves only read-only tools unless --access allows
    more. Serving the primary of two, it adds tools that use both, such as
    replicate_to_secondary with --access destructive. PIHOLE_SECONDARY_URL and
    PIHOLE_SECONDARY_PASSWORD name a secondary. It needs the mcp extra.
    """
    try:
        from gravitywell.mcp import Access, create_server  # noqa: PLC0415 - FastMCP only when the server runs.
    except ModuleNotFoundError as error:
        if (error.name or "").startswith("gravitywell"):
            raise
        raise click.ClickException(_NO_EXTRA) from error
    # The server closes the clients when it stops.
    api, secondary = pi_holes.for_server(pihole)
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
