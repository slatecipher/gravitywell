"""`gravitywell trust`, which prints a Pi-hole's key pin, to pin it.

It connects without checking the certificate, since that's what it's for,
and closes the connection after the handshake: it sends no request, and so
no password.
"""

import hashlib
import ssl

import click
from cryptography.x509.oid import NameOID
from httpx2 import URL, InvalidURL

from gravitywell._tls import _certificate, expiry, key_pin  # pyright: ignore[reportPrivateUsage]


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
    """Fetch a Pi-hole's certificate, print what identifies it, return it."""
    der = fetch_certificate(host, port)
    click.echo(f"Pi-hole:      {host}:{port}")
    click.echo(f"Subject:      CN={common_name(der)}")
    click.echo(f"Expires:      {expiry(der)}")
    click.echo(f"Fingerprint:  SHA256 {fingerprint(der)}")
    click.echo(f"Key pin:      {key_pin(der)}")
    return der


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
@click.argument("address", metavar="HOST")
@click.option(
    "--port", type=click.IntRange(1, 65535), help="The Pi-hole's HTTPS port, if not 443 or the URL's.", default=None
)
def trust_command(address: str, port: int | None) -> None:
    """Print a Pi-hole's certificate key pin, to trust it with.

    HOST is the Pi-hole's address, such as 192.168.1.2, or its https:// URL.
    It fetches the certificate without checking it and sends nothing. Make
    sure it's your Pi-hole's, by its fingerprint (the web interface shows the
    certificate in your browser) or because you trust the network you're on,
    then save it with gravitywell setup, set PIHOLE_KEY_PIN for gravitywell
    --env, or pass verify=pihole_key(PIN) from gravitywell.tls.

    A Pi-hole renews the certificate it made itself every 45 days by default,
    with a new key: run this again then, or set its webserver.tls.validity to
    0 and run sudo pihole-FTL --gen-x509 /etc/pihole/tls.pem once, for a
    certificate that lasts about 30 years.
    """
    host, port = host_and_port(address, port)
    show_certificate(host, port)
    click.echo("\nTo trust it: gravitywell setup, PIHOLE_KEY_PIN=PIN with --env, or verify=pihole_key(PIN).")
