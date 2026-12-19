"""`gravitywell trust`, which prints a Pi-hole's key pin, or saves it.

It connects without checking the certificate, since that's what it's for,
and closes the connection after the handshake: it sends no request, and so
no password.
"""

import dataclasses
import hashlib
import ssl
from pathlib import Path

import click
from cryptography.x509.oid import NameOID
from httpx2 import URL, InvalidURL

from gravitywell._cli.pi_holes import PiHoles, pass_pi_holes
from gravitywell._config import CONFIG_FILE, KeyPin, PiHoleName, SavedPiHole, SavedPiHoles, save_config
from gravitywell._tls import _certificate, expiry, key_pin, normal_pin  # pyright: ignore[reportPrivateUsage]

_TRUST_QUESTION = (
    "\nIs this your Pi-hole's certificate? Compare its fingerprint with the one your browser shows for the web "
    "interface, or trust the network you're on. Trust its key"
)


def fetch_certificate(host: str, port: int = 443, timeout: float = 10.0) -> bytes:
    """Return the DER certificate a TLS server presents, sending nothing.

    Raises:
        OSError: If the server can't be reached, or the handshake fails.
    """
    pem = ssl.get_server_certificate((host, port), timeout=timeout)  # unchecked: it's shown to check by eye
    return ssl.PEM_cert_to_DER_cert(pem)


def common_name(der: bytes) -> str:
    """Return a DER certificate's subject common name, or `unknown`."""
    try:
        names = _certificate(der).subject.get_attributes_for_oid(NameOID.COMMON_NAME)
    except ValueError:
        return "unknown"
    return str(names[0].value) if names else "unknown"


def fingerprint(der: bytes) -> str:
    """Return a certificate's SHA-256 fingerprint, as colon-separated hex."""
    digest = hashlib.sha256(der).digest()
    return ":".join(f"{byte:02X}" for byte in digest)


def show_certificate(host: str, port: int) -> bytes:
    """Fetch a Pi-hole's certificate, print what identifies it, return it.

    Raises:
        OSError: If the Pi-hole can't be reached, or the handshake fails.
    """
    der = fetch_certificate(host, port)
    click.echo(f"Pi-hole:      {host}:{port}")
    click.echo(f"Subject:      CN={common_name(der)}")
    click.echo(f"Expires:      {expiry(der)}")
    click.echo(f"Fingerprint:  SHA256 {fingerprint(der)}")
    click.echo(f"Key pin:      {key_pin(der)}")
    return der


def choose_pin(der: bytes, saved: bool | Path | KeyPin | None) -> KeyPin | None:
    """Keep a saved pin that matches, else ask whether to trust the key.

    It returns the saved pin itself when the key matches it, a new `KeyPin`
    if you trust the key, or `None` if you don't.
    """
    if isinstance(saved, KeyPin) and normal_pin(saved.pin) == key_pin(der):
        click.echo("Its key matches the saved pin.")
        return saved
    if isinstance(saved, KeyPin):
        click.echo(f"Its key doesn't match the saved pin, {saved.pin}: the Pi-hole may have renewed its certificate.")
    return KeyPin(key_pin(der)) if click.confirm(_TRUST_QUESTION, default=False) else None


def host_and_port(address: str, port: int | None) -> tuple[str, int]:
    """Split a Pi-hole's host or `https://` URL into its host and port.

    Raises:
        click.BadParameter: If it's a URL that isn't `https://`, or has no host.
    """
    if "://" not in address:
        return address.strip().strip("[]"), port or 443
    try:
        url = URL(address.strip())
    except InvalidURL:
        url = None
    if url is None or url.scheme != "https" or not url.host:
        raise click.BadParameter("Give the Pi-hole's host, such as 192.168.1.2, or its https:// URL.")
    return url.host, port or url.port or 443


@click.command(name="trust")
@click.argument("address", metavar="[HOST]", required=False)
@click.option(
    "--port", type=click.IntRange(1, 65535), help="The Pi-hole's HTTPS port, if not 443 or the URL's.", default=None
)
@click.option(
    "--save",
    type=click.Choice(["primary", "secondary"]),
    help="Fetch the certificate of this saved Pi-hole, at its saved URL, and save its key pin, if you trust it.",
)
@pass_pi_holes
def trust_command(pi_holes: PiHoles, address: str | None, port: int | None, save: PiHoleName | None) -> None:
    """Print a Pi-hole's certificate key pin, or save it for a saved Pi-hole.

    HOST is the Pi-hole's address, such as 192.168.1.2, or its https:// URL.
    It fetches the certificate without checking it and sends nothing. Make
    sure it's your Pi-hole's, by its fingerprint (the web interface shows the
    certificate in your browser) or because you trust the network you're on,
    then save it with gravitywell setup, set PIHOLE_KEY_PIN for gravitywell
    --env, or pass verify=pihole_key(PIN) from gravitywell.tls.

    With --save primary or --save secondary, and no HOST, it fetches that
    saved Pi-hole's certificate, asks whether to trust its key, and saves the
    pin in config.toml, keeping everything else.

    A Pi-hole renews the certificate it made itself every 45 days by default,
    with a new key: pin it again then, or set its webserver.tls.validity to 0
    and run sudo pihole-FTL --gen-x509 /etc/pihole/tls.pem once, for a
    certificate that lasts about 30 years.
    """
    if address is not None and save is not None:
        raise click.UsageError("Give HOST or --save, not both: --save uses the saved Pi-hole's URL.")
    if save is not None:
        _save_pin(pi_holes, save, port)
        return
    if address is None:
        raise click.UsageError("Give the Pi-hole's HOST, or --save primary or --save secondary for a saved Pi-hole.")
    _show(*host_and_port(address, port))
    click.echo("\nTo trust it: gravitywell setup, PIHOLE_KEY_PIN=PIN with --env, or verify=pihole_key(PIN).")


def _show(host: str, port: int) -> bytes:
    """Show a Pi-hole's certificate, raising `ClickException` if it can't."""
    try:
        return show_certificate(host, port)
    except OSError as error:
        why = error.strerror or str(error) or type(error).__name__
        raise click.ClickException(f"Couldn't fetch the certificate of {host}:{port}: {why}.") from error


def _save_pin(pi_holes: PiHoles, name: PiHoleName, port: int | None) -> None:
    """Fetch a saved Pi-hole's certificate, and save its pin if trusted."""
    saved = pi_holes.saved()
    pi_hole = saved.primary if name == "primary" else saved.secondary
    if pi_hole is None:
        raise click.UsageError("No secondary is saved: save one with `gravitywell setup --pihole secondary`.")
    if URL(pi_hole.url).scheme != "https":
        raise click.UsageError(f"The saved {name}, {pi_hole.url}, doesn't use HTTPS: it has no certificate to trust.")
    pin = choose_pin(_show(*host_and_port(pi_hole.url, port)), pi_hole.verify)
    if pin is None:
        click.echo("Saved nothing.")
        return
    if pin is pi_hole.verify:
        return
    _replace(saved, name, dataclasses.replace(pi_hole, verify=pin), pi_holes.directory)
    click.echo(f"\nSaved the {name}'s key pin in {pi_holes.directory / CONFIG_FILE}.")


def _replace(saved: SavedPiHoles, name: PiHoleName, pi_hole: SavedPiHole, directory: Path) -> None:
    """Save the Pi-holes with `name`'s replaced by `pi_hole`."""
    if name == "primary":
        save_config(pi_hole, saved.secondary, directory=directory)
    else:
        save_config(saved.primary, pi_hole, directory=directory)
