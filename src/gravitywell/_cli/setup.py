"""`gravitywell setup`, which saves the Pi-holes to use.

It saves a primary Pi-hole, and optionally a secondary, which
`gravitywell.config.load_config()` loads.
"""

import ssl
from pathlib import Path

import click
from httpx2 import URL, HTTPStatusError, RequestError
from pydantic import ValidationError

from gravitywell import PiHole, PiHoleAuth
from gravitywell._cli.errors import reason
from gravitywell._cli.pi_holes import PiHoles, pass_pi_holes
from gravitywell._cli.trust import show_certificate
from gravitywell._config import (
    CONFIG_FILE,
    CREDENTIALS_FILE,
    KeyPin,
    PiHoleName,
    SavedPiHole,
    is_valid_url,
    save_config,
    ssl_context,
)
from gravitywell._tls import key_pin, pihole_key


@click.command(name="setup")
@pass_pi_holes
def setup_command(pi_holes: PiHoles) -> None:
    """Save a primary Pi-hole, and optionally a secondary.

    It asks for each Pi-hole's URL and application password, logs in to check
    them, and saves them. For an https:// URL, it shows the Pi-hole's
    certificate and offers to trust its key, else asks how to check it. It
    saves the URLs and checks in config.toml, and the passwords in
    credentials.toml, which only you can read. It saves them in the folder
    --config names, else $GRAVITYWELL_CONFIG_DIR, else
    $XDG_CONFIG_HOME/gravitywell, else ~/.config/gravitywell, where the other
    commands and gravitywell.config.load_config() read them.
    """
    directory = pi_holes.directory
    if (directory / CONFIG_FILE).exists():
        click.confirm(f"Pi-holes are saved in {directory} already. Replace them?", abort=True)
    primary = _ask("primary")
    secondary = _ask("secondary") if click.confirm("\nAdd a secondary Pi-hole?", default=False) else None
    save_config(primary, secondary, directory=directory)

    click.echo(f"\nSaved {CONFIG_FILE} and {CREDENTIALS_FILE} in {directory}.")


def _ask(name: PiHoleName) -> SavedPiHole:
    """Ask for a Pi-hole's settings until it logs in, or you save it anyway."""
    click.echo(f"\nThe {name} Pi-hole")
    url: str | None = None
    while True:
        url = click.prompt("URL, such as http://pi.hole", default=url, value_proc=_parse_url)
        verify = _ask_verify(URL(url)) if URL(url).scheme == "https" else True
        # An empty password is for a Pi-hole that has none.
        password: str = click.prompt("Application password", default="", hide_input=True, show_default=False)
        problem = _check(url, password, verify)
        if problem is None or click.confirm(f"{problem} Save it anyway?", default=False):
            return SavedPiHole(url, password, verify)


def _ask_verify(url: URL) -> bool | Path | KeyPin:
    """Offer to trust the Pi-hole's key, else ask how to check its certificate.

    It fetches the certificate without checking it, and sends nothing, so it
    can be shown to check by eye before the password is sent.
    """
    try:
        der = show_certificate(url.host, url.port or 443)
    except OSError as error:
        click.echo(f"Couldn't fetch its certificate: {error.strerror or error}.", err=True)
    else:
        if click.confirm(
            "\nIs this your Pi-hole's certificate? Compare its fingerprint with the one your browser shows for "
            "the web interface, or trust the network you're on. Trust its key",
            default=False,
        ):
            return KeyPin(key_pin(der))
    return click.prompt("Check its certificate: true, false, or a CA file", default="true", value_proc=_parse_verify)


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


def _check(url: str, password: str, verify: bool | Path | KeyPin) -> str | None:
    """Log in to a Pi-hole and read its version, or say what went wrong."""
    try:
        with PiHole(url, auth=PiHoleAuth(password), verify=_context(verify)) as api:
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


def _context(verify: bool | Path | KeyPin) -> ssl.SSLContext | bool:
    if isinstance(verify, KeyPin):
        return pihole_key(verify.pin)
    return ssl_context(verify) if isinstance(verify, Path) else verify
