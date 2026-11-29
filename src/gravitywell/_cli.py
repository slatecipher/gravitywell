"""The `gravitywell` command: `gravitywell setup` saves the Pi-holes to use.

It saves a primary Pi-hole, and optionally a secondary, which
`gravitywell.config.load_config()` loads.
"""

from pathlib import Path
from typing import Any

import click
from httpx2 import URL, HTTPStatusError, RequestError, Response
from pydantic import ValidationError

from gravitywell import PiHole, PiHoleAuth
from gravitywell._config import (
    CONFIG_FILE,
    PiHoleName,
    SavedPiHole,
    default_dir,
    env_file,
    is_valid_url,
    save_config,
    ssl_context,
)

_CONTEXT: dict[str, Any] = {"help_option_names": ["-h", "--help"], "max_content_width": 100}


@click.group(context_settings=_CONTEXT)
def cli() -> None:
    """gravitywell, a third-party client for the Pi-hole v6 REST API."""


@cli.command()
def setup() -> None:
    """Save a primary Pi-hole, and optionally a secondary.

    It asks for each Pi-hole's URL and application password, logs in to check
    them, and saves them in ~/.config/gravitywell, or
    $XDG_CONFIG_HOME/gravitywell: the URLs in config.toml, and each password in
    a .env file only you can read. gravitywell.config.load_config() loads them.
    """
    directory = default_dir()
    if (directory / CONFIG_FILE).exists():
        click.confirm(f"Pi-holes are saved in {directory} already. Replace them?", abort=True)
    primary = _ask("primary")
    secondary = _ask("secondary") if click.confirm("\nAdd a secondary Pi-hole?", default=False) else None
    old_secondary = env_file(directory, "secondary")
    removes_old_secondary = secondary is None and old_secondary.exists()
    save_config(primary, secondary)

    names: list[PiHoleName] = ["primary"] if secondary is None else ["primary", "secondary"]
    files = [CONFIG_FILE, *(env_file(directory, name).name for name in names)]
    click.echo(f"\nSaved {', '.join(files[:-1])} and {files[-1]} in {directory}.")
    if removes_old_secondary:
        click.echo(f"Removed {old_secondary.name}, the password of the secondary saved before.")


def _ask(name: PiHoleName) -> SavedPiHole:
    """Ask for a Pi-hole's settings until it logs in, or you save it anyway."""
    click.echo(f"\nThe {name} Pi-hole")
    url: str | None = None
    while True:
        url = click.prompt("URL, such as http://pi.hole", default=url, value_proc=_parse_url)
        # An empty password is for a Pi-hole that has none.
        password: str = click.prompt("Application password", default="", hide_input=True, show_default=False)
        verify: bool | Path = True
        if URL(url).scheme == "https":
            verify = click.prompt(
                "Check its certificate: true, false, or a CA file", default="true", value_proc=_parse_verify
            )
        problem = _check(url, password, verify)
        if problem is None or click.confirm(f"{problem} Save it anyway?", default=False):
            return SavedPiHole(url, password, verify)


def _parse_url(value: str) -> str:
    url = value.strip()
    if not is_valid_url(url):
        raise click.BadParameter("Give an http:// or https:// URL, such as http://pi.hole.")
    return url


def _parse_verify(value: str) -> bool | Path:
    """Read the certificate check: `true`, `false`, or a CA file that loads.

    A CA file is saved as an absolute path, since `load_config()` reads a
    relative one against the folder it saves in, not the working directory.
    """
    answer = value.strip()
    if answer.lower() in ("true", "yes", "1"):
        return True
    if answer.lower() in ("false", "no", "0"):
        return False
    ca_file = Path(answer).expanduser().resolve()
    try:
        ssl_context(ca_file)
    except ValueError as error:
        raise click.BadParameter(str(error)) from error
    except OSError as error:
        raise click.BadParameter(f"Can't read {error.filename}: {error.strerror}.") from error
    return ca_file


def _check(url: str, password: str, verify: bool | Path) -> str | None:
    """Log in to a Pi-hole and read its version, or say what went wrong."""
    try:
        context = ssl_context(verify) if isinstance(verify, Path) else verify
        with PiHole(url, auth=PiHoleAuth(password), verify=context) as api:
            version = api.info.version().version.core.local.version
    except HTTPStatusError as error:
        if error.response.status_code == 401:
            return "The Pi-hole refused the password."
        return f"{url} answered {error.response.status_code} ({_reason(error.response)}). Is it a Pi-hole v6?"
    except RequestError as error:
        # Some errors, such as timeouts, have no message.
        return f"Couldn't reach {url}: {str(error) or type(error).__name__}."
    except ValidationError:
        return f"{url} doesn't answer as a Pi-hole v6 does."
    click.echo(f"Logged in to Pi-hole {version} at {url}." if version else f"Logged in to the Pi-hole at {url}.")
    return None


def _reason(response: Response) -> str:
    """Return the Pi-hole's reason for an error, or the status's name."""
    try:
        return str(response.json()["error"]["message"])
    except (ValueError, KeyError, TypeError):
        return response.reason_phrase
