"""`gravitywell setup`, which saves the Pi-holes to use, or updates them.

It saves any number, each with a name, which
`gravitywell.config.load_config()` loads. With Pi-holes saved, each question
offers the saved answer, so Enter keeps it.
"""

import ssl
from collections.abc import Collection
from pathlib import Path

import click
from httpx2 import URL, HTTPStatusError, RequestError
from pydantic import ValidationError

from gravitywell import PiHole, PiHoleAuth
from gravitywell._cli.errors import reason
from gravitywell._cli.pi_holes import PiHoles, pass_pi_holes
from gravitywell._cli.trust import choose_pin, show_certificate
from gravitywell._config import (
    CONFIG_FILE,
    CREDENTIALS_FILE,
    NAME_RULE,
    KeyPin,
    SavedPiHole,
    is_valid_name,
    is_valid_url,
    save_config,
    ssl_context,
)
from gravitywell._tls import pihole_key

type Check = bool | Path | KeyPin

# The name offered for the first Pi-hole, for a network with only one.
_FIRST_NAME = "pihole"


def _name_option(ctx: click.Context, param: click.Parameter, value: str | None) -> str | None:
    return None if value is None else _parse_name(value)


@click.command(name="setup")
@click.option(
    "--pihole",
    metavar="NAME",
    callback=_name_option,
    help="Update or add only the Pi-hole of this name, keeping the others as saved.",
)
@pass_pi_holes
def setup_command(pi_holes: PiHoles, pihole: str | None) -> None:
    """Save your Pi-holes, each with a name, or update them.

    It asks for each Pi-hole's name, URL and application password, logs in to
    check them, and saves them. For an https:// URL, it shows the Pi-hole's
    certificate and offers to trust its key, else asks how to check it. It
    saves the URLs and checks in config.toml, and the passwords in
    credentials.toml, which only you can read. It saves them in the folder
    --config names, else $GRAVITYWELL_CONFIG_DIR, else
    $XDG_CONFIG_HOME/gravitywell, else ~/.config/gravitywell, where the other
    commands and gravitywell.config.load_config() read them.

    With Pi-holes saved, each question offers the saved answer: press Enter
    to keep it, as for a password that hasn't changed. --pihole updates or
    adds one Pi-hole and keeps the others.
    """
    directory = pi_holes.directory
    saved = _saved(pi_holes)
    chosen = _update_all(saved, directory) if pihole is None else _update_one(saved, pihole, directory)
    save_config(chosen, directory=directory)

    click.echo(f"\nSaved {CONFIG_FILE} and {CREDENTIALS_FILE} in {directory}.")


def _saved(pi_holes: PiHoles) -> list[SavedPiHole]:
    """Read the saved Pi-holes: none with none saved, or none readable.

    Saved files it can't read, such as gravitywell 0.7's, can be replaced,
    once you say so.
    """
    if not (pi_holes.directory / CONFIG_FILE).exists():
        return []
    try:
        return pi_holes.saved()
    except click.ClickException as error:
        click.echo(error.format_message(), err=True)
        click.confirm(f"Replace the Pi-holes saved in {pi_holes.directory}?", abort=True)
        return []


def _update_all(saved: list[SavedPiHole], directory: Path) -> list[SavedPiHole]:
    """Ask for each saved Pi-hole's settings, then for more Pi-holes.

    A single saved Pi-hole is kept without asking, and dropping every one of
    several asks for a new one, so there's always one to save.
    """
    if saved:
        click.confirm(f"Pi-holes are saved in {directory}. Update them?", default=True, abort=True)
    chosen = [
        _ask(pi_hole.name, pi_hole, directory)
        for pi_hole in saved
        if len(saved) == 1 or click.confirm(f"\nKeep the {pi_hole.name} Pi-hole?", default=True)
    ]
    if not chosen:
        chosen.append(_ask(_ask_name([]), None, directory))
    while click.confirm("\nAdd another Pi-hole?", default=False):
        chosen.append(_ask(_ask_name([pi_hole.name for pi_hole in chosen]), None, directory))
    return chosen


def _update_one(saved: list[SavedPiHole], name: str, directory: Path) -> list[SavedPiHole]:
    """Ask for the settings of the Pi-hole of that name, saved or new.

    It asks before adding one to those saved, in case the name is misspelled.
    """
    if any(pi_hole.name == name for pi_hole in saved):
        return [_ask(name, pi_hole, directory) if pi_hole.name == name else pi_hole for pi_hole in saved]
    if saved:
        names = ", ".join(pi_hole.name for pi_hole in saved)
        click.confirm(f"No Pi-hole is named {name}: there's {names}. Add it?", default=True, abort=True)
    return [*saved, _ask(name, None, directory)]


def _ask_name(taken: Collection[str]) -> str:
    """Ask for a new Pi-hole's name, until it's one not taken."""

    def parse(value: str) -> str:
        name = _parse_name(value)
        if name in taken:
            raise click.BadParameter(f"There's already one named {name}.")
        return name

    return click.prompt("\nName, such as upstairs", default=None if taken else _FIRST_NAME, value_proc=parse)


def _ask(name: str, saved: SavedPiHole | None, directory: Path) -> SavedPiHole:
    """Ask for a Pi-hole's settings until it logs in, or you save it anyway.

    Each question offers the saved answer, if any.
    """
    click.echo(f"\nThe {name} Pi-hole")
    url = saved and saved.url
    while True:
        url = click.prompt("URL, such as http://pi.hole", default=url, value_proc=_parse_url)
        verify = _ask_verify(URL(url), saved and saved.verify) if URL(url).scheme == "https" else True
        password = _ask_password(saved and saved.password)
        problem = _check(url, password, verify, directory)
        if problem is None or click.confirm(f"{problem} Save it anyway?", default=False):
            return SavedPiHole(name, url, password, verify)


def _ask_password(saved: str | None) -> str:
    """Ask for the password, hidden: Enter keeps the saved one, if any.

    An empty password is for a Pi-hole that has none.
    """
    if saved is None:
        return click.prompt("Application password", default="", hide_input=True, show_default=False)
    return click.prompt(
        "Application password (Enter keeps the saved one)", default=saved, hide_input=True, show_default=False
    )


def _ask_verify(url: URL, saved: Check | None) -> Check:
    """Offer to trust the Pi-hole's key, else ask how to check its certificate.

    It fetches the certificate without checking it, and sends nothing, so it
    can be shown to check by eye before the password is sent. A saved pin the
    key matches is kept without asking, as is a saved pin when the
    certificate can't be fetched, for the login to check.
    """
    try:
        der = show_certificate(url.host, url.port or 443)
    except OSError as error:
        click.echo(f"Couldn't fetch its certificate: {error.strerror or error}.", err=True)
        if isinstance(saved, KeyPin):
            click.echo("Keeping the saved key pin.")
            return saved
    else:
        pin = choose_pin(der, saved)
        if pin is not None:
            return pin
    if saved is None or isinstance(saved, KeyPin):
        return click.prompt(
            "Check its certificate: true, false, or a CA file", default="true", value_proc=_parse_verify
        )
    # The saved answer, as written: a relative CA file is the folder's.
    answer = str(saved).lower() if isinstance(saved, bool) else str(saved)
    return click.prompt(
        "Check its certificate: true, false, or a CA file",
        default=answer,
        value_proc=lambda value: saved if value == answer else _parse_verify(value),
    )


def _parse_name(value: str) -> str:
    name = value.strip()
    if not is_valid_name(name):
        raise click.BadParameter(f"Not a name for a Pi-hole: {NAME_RULE}")
    return name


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


def _check(url: str, password: str, verify: Check, directory: Path) -> str | None:
    """Log in to a Pi-hole and read its version, or say what went wrong."""
    try:
        with PiHole(url, auth=PiHoleAuth(password), verify=_context(verify, directory)) as api:
            version = api.info.version().version.core.local.version
    except HTTPStatusError as error:
        if error.response.status_code == 401:
            return "The Pi-hole refused the password."
        return f"{url} answered {error.response.status_code} ({reason(error)}). Is it a Pi-hole v6?"
    except RequestError as error:
        # Some errors, such as timeouts, have no message.
        return f"Couldn't reach {url}: {str(error) or type(error).__name__}."
    except ValidationError:
        return f"{url} doesn't answer as a Pi-hole v6 does."
    click.echo(f"Logged in to Pi-hole {version} at {url}." if version else f"Logged in to the Pi-hole at {url}.")
    return None


def _context(verify: Check, directory: Path) -> ssl.SSLContext | bool:
    if isinstance(verify, KeyPin):
        return pihole_key(verify.pin)
    # A saved relative CA file is the folder's; an absolute one replaces it.
    return ssl_context(directory / verify.expanduser()) if isinstance(verify, Path) else verify
