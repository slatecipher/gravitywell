"""`gravitywell token`, which manages the tokens `gravitywell mcp --http` takes.

It saves them in `tokens.toml`, which `gravitywell.config.load_tokens()` loads.
"""

import click

from gravitywell._areas import known_areas
from gravitywell._cli.shared import CONTEXT, split_areas
from gravitywell._config import default_dir
from gravitywell._tokens import (
    ACCESS_LEVELS,
    TOKENS_FILE,
    AccessLevel,
    TokenConfig,
    hash_token,
    is_valid_name,
    load_tokens,
    new_token,
    save_tokens,
)

_NO_TOKENS_FILE = "No tokens are saved: gravitywell mcp --http serves without them. Add one with gravitywell token add."
_NO_TOKENS_LEFT = (
    "No tokens are saved, so gravitywell mcp --http refuses every request. Add one with gravitywell token add, or "
    "delete {file} to serve without tokens."
)


def load_saved_tokens() -> list[TokenConfig] | None:
    """Load the saved tokens, or `None` if none were ever saved.

    A wrong `tokens.toml` raises an error that names it.
    """
    try:
        return load_tokens()
    except FileNotFoundError:
        return None
    except OSError as error:
        raise click.ClickException(f"Can't read {error.filename}: {error.strerror}.") from error
    except ValueError as error:
        raise click.ClickException(str(error)) from error


def _describe(token: TokenConfig) -> str:
    return "every area" if token.areas is None else ", ".join(token.areas)


@click.group(name="token", context_settings=CONTEXT)
def token_command() -> None:
    """Manage the tokens gravitywell mcp --http accepts.

    With a token saved, gravitywell mcp --http refuses a request without one,
    and offers each token only the tools its access level and areas allow. A
    client sends its token in the header Authorization: Bearer <token>. They're
    saved as hashes in tokens.toml, next to the saved Pi-holes: a token is shown
    only when it's added.
    """


@token_command.command(name="add")
@click.argument("name")
@click.option(
    "--access",
    type=click.Choice(ACCESS_LEVELS),
    default="read",
    show_default=True,
    help="What the token's tools may do: read changes nothing, write also adds, such as rules and lists, and "
    "destructive allows every tool.",
)
@click.option(
    "--areas", callback=split_areas, help="Comma-separated API areas it may use, such as stats,queries. All by default."
)
def add_command(name: str, access: AccessLevel, areas: list[str] | None) -> None:
    """Add a token for NAME, such as alice, and print it.

    It prints the token alone, on standard output, once: copy it into the MCP
    client then. NAME, up to 64 letters, digits, - and _, appears in the
    server's log with each tool call.
    """
    if not is_valid_name(name):
        raise click.BadParameter("Use up to 64 letters, digits, - and _.", param_hint="NAME")
    if areas is not None:
        known = known_areas()
        unknown = sorted(set(areas) - set(known))
        if not areas or unknown:
            problem = f"Unknown areas: {', '.join(unknown)}." if unknown else "Give at least one area."
            raise click.BadParameter(f"{problem} The areas are {', '.join(known)}.", param_hint="--areas")
    tokens = load_saved_tokens() or []
    if any(token.name == name for token in tokens):
        raise click.UsageError(f"A token for {name} is saved already: remove it first, with gravitywell token remove.")
    token = new_token()
    saved = TokenConfig(name, hash_token(token), access, None if areas is None else tuple(dict.fromkeys(areas)))
    save_tokens([*tokens, saved])
    click.echo(
        f"Saved a token for {name}, with {access} access to {_describe(saved)}. A running gravitywell mcp accepts it "
        "once restarted. Copy it now, as it isn't shown again:",
        err=True,
    )
    click.echo(token)


@token_command.command(name="list")
def list_command() -> None:
    """List the saved tokens' names, access levels and areas: never a token."""
    tokens = load_saved_tokens()
    if tokens is None:
        click.echo(_NO_TOKENS_FILE)
        return
    if not tokens:
        click.echo(_NO_TOKENS_LEFT.format(file=default_dir() / TOKENS_FILE))
        return
    width = max(len(token.name) for token in tokens)
    levels = max(len(token.access) for token in tokens)
    for token in tokens:
        click.echo(f"{token.name:<{width}}  {token.access:<{levels}}  {_describe(token)}")


@token_command.command(name="remove")
@click.argument("name")
def remove_command(name: str) -> None:
    """Remove NAME's token: a running server refuses it once restarted."""
    tokens = load_saved_tokens() or []
    kept = [token for token in tokens if token.name != name]
    if len(kept) == len(tokens):
        raise click.UsageError(f"No token for {name} is saved. gravitywell token list lists them.")
    save_tokens(kept)
    click.echo(f"Removed {name}'s token. Restart a running gravitywell mcp to refuse it.")
    if not kept:
        click.echo(_NO_TOKENS_LEFT.format(file=default_dir() / TOKENS_FILE))
