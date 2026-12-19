"""Trusting a Pi-hole's certificate, against a real TLS server on 127.0.0.1.

Each test starts a TLS server in a thread and connects through the real
clients and httpx2's real transports, sync and async. The server records what
it received, so a refused connection can be shown to have carried no request,
and so no password.

The certificates are `conftest.py`'s `tls_files`, made for each run and shaped
like the ones FTL makes.
"""

import base64
import hashlib
import ssl
import subprocess  # noqa: S404 - checks the pin against openssl's
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from cryptography import x509
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from cryptography.x509.oid import NameOID

import gravitywell._tls
from gravitywell import AsyncPiHole, PiHole, PiHoleAuth
from gravitywell._cli.trust import common_name, fetch_certificate
from gravitywell._tls import _check, expiry, normal_pin  # pyright: ignore[reportPrivateUsage]
from gravitywell.tls import key_pin, pihole_certificate, pihole_key

# conftest.py's `tls_server`: start(certificate, key) -> TLSServer, with
# `port` and `connections()`.
type StartServer = Callable[[str, str], Any]


# A pin in its usual form, to check the other forms against.
SOME_PIN = "e2TX6BOtt4lpKg72nUFCeZ03r6FZiZGM4rzTTKDlwFI="


def der(path: Path) -> bytes:
    # The first certificate of the file: the Pi-hole's own, not its authority.
    end = "-----END CERTIFICATE-----"
    return ssl.PEM_cert_to_DER_cert(path.read_text().split(end)[0] + end)


@pytest.fixture
def pin(tls_files: Path) -> str:
    """The pin of the Pi-hole's key, in `pihole.pem`."""
    return key_pin(der(tls_files / "pihole.pem"))


def client(port: int, verify: ssl.SSLContext | bool) -> PiHole:
    return PiHole(f"https://127.0.0.1:{port}", auth=PiHoleAuth("password"), verify=verify)


def test_the_pin_is_what_openssl_computes(tls_files: Path, pin: str) -> None:
    command = ["openssl", "pkey", "-in", str(tls_files / "pihole.key"), "-pubout", "-outform", "DER"]
    spki = subprocess.run(command, check=True, capture_output=True).stdout  # noqa: S603, S607
    assert pin == base64.b64encode(hashlib.sha256(spki).digest()).decode()


def test_a_renewed_certificate_keeps_the_pin_and_an_impostor_doesnt(tls_files: Path, pin: str) -> None:
    assert key_pin(der(tls_files / "renewed.pem")) == pin
    assert der(tls_files / "renewed.pem") != der(tls_files / "pihole.pem")
    assert key_pin(der(tls_files / "impostor.pem")) != pin


@pytest.mark.parametrize("certificate", ["pihole.pem", "renewed.pem"])
def test_the_same_key_is_trusted(certificate: str, tls_server: StartServer, pin: str) -> None:
    server = tls_server(certificate, "pihole.key")
    with client(server.port, pihole_key(pin)) as api:
        assert api.dns.blocking().blocking == "enabled"
    login, request, logout = server.connections(3)
    assert login.startswith(b"POST /api/auth ")
    assert request.startswith(b"GET /api/dns/blocking ")
    assert b"x-ftl-sid: sid-1" in request.lower()
    assert logout.startswith(b"DELETE /api/auth ")


def test_an_impostor_is_refused_before_the_login(tls_server: StartServer, pin: str) -> None:
    server = tls_server("impostor.pem", "impostor.key")
    with client(server.port, pihole_key(pin)) as api, pytest.raises(Exception, match="doesn't match the pin"):
        api.dns.blocking()
    assert server.connections() == [b""]  # connected, then sent nothing: no password


@pytest.mark.anyio
@pytest.mark.parametrize("certificate", ["pihole.pem", "renewed.pem"])
async def test_async_the_same_key_is_trusted(certificate: str, tls_server: StartServer, pin: str) -> None:
    server = tls_server(certificate, "pihole.key")
    auth = PiHoleAuth("password")
    async with AsyncPiHole(f"https://127.0.0.1:{server.port}", auth=auth, verify=pihole_key(pin)) as api:
        assert (await api.dns.blocking()).blocking == "enabled"
    assert server.connections(3)[1].startswith(b"GET /api/dns/blocking ")


@pytest.mark.anyio
async def test_async_an_impostor_is_refused_before_the_login(tls_server: StartServer, pin: str) -> None:
    server = tls_server("impostor.pem", "impostor.key")
    auth = PiHoleAuth("password")
    async with AsyncPiHole(f"https://127.0.0.1:{server.port}", auth=auth, verify=pihole_key(pin)) as api:
        with pytest.raises(Exception, match="doesn't match the pin"):
            await api.dns.blocking()
    assert server.connections() == [b""]


def test_a_mismatch_says_the_pi_hole_may_have_renewed_its_certificate(tls_server: StartServer, pin: str) -> None:
    server = tls_server("impostor.pem", "impostor.key")
    with client(server.port, pihole_key(pin)) as api, pytest.raises(Exception) as error:
        api.dns.blocking()
    assert "every 45 days by default, with a new key" in str(error.value)
    assert "`gravitywell trust HOST`" in str(error.value)


def test_the_default_check_refuses_a_pi_holes_own_certificate(tls_server: StartServer) -> None:
    server = tls_server("pihole.pem", "pihole.key")
    with client(server.port, True) as api, pytest.raises(Exception, match="CERTIFICATE_VERIFY_FAILED"):
        api.dns.blocking()
    assert server.connections() == [b""]


@pytest.mark.parametrize("trusted", ["authority", "certificate"])
def test_pihole_certificate_trusts_the_certificate_or_its_authority(
    trusted: str, tls_server: StartServer, tls_files: Path
) -> None:
    # Python 3.13+ sets VERIFY_X509_STRICT, which refuses the authority (no
    # key usage, like a Pi-hole's): pihole_certificate clears it, skips the
    # name check, as the address isn't in the certificate's names, and trusts
    # the Pi-hole's own certificate, which isn't self-signed, as an anchor.
    server = tls_server("pihole.pem", "pihole.key")
    pem = (
        (tls_files / "pihole-ca.pem").read_text()
        if trusted == "authority"
        else ssl.DER_cert_to_PEM_cert(der(tls_files / "pihole.pem"))
    )
    context = pihole_certificate(pem)
    assert not context.verify_flags & ssl.VERIFY_X509_STRICT
    assert not context.check_hostname
    with client(server.port, context) as api:
        assert api.dns.blocking().blocking == "enabled"


@pytest.mark.parametrize("form", ["path", "text", "bytes"])
def test_pihole_certificate_takes_a_path_or_pem(form: str, tls_files: Path) -> None:
    path = tls_files / "pihole-ca.pem"
    value = {"path": path, "text": path.read_text(), "bytes": path.read_bytes()}[form]
    assert isinstance(pihole_certificate(value), ssl.SSLContext)


def test_pihole_certificate_refuses_an_impostor(tls_server: StartServer, tls_files: Path) -> None:
    server = tls_server("impostor.pem", "impostor.key")
    with (
        client(server.port, pihole_certificate(tls_files / "pihole-ca.pem")) as api,
        pytest.raises(Exception, match="CERTIFICATE_VERIFY_FAILED"),
    ):
        api.dns.blocking()
    assert server.connections() == [b""]


def test_pihole_certificate_refuses_a_renewed_certificate(tls_server: StartServer, tls_files: Path) -> None:
    # Same key, same name, but another certificate: the key pin trusts it,
    # the certificate doesn't.
    server = tls_server("renewed.pem", "pihole.key")
    with (
        client(server.port, pihole_certificate(ssl.DER_cert_to_PEM_cert(der(tls_files / "pihole.pem")))) as api,
        pytest.raises(Exception, match="CERTIFICATE_VERIFY_FAILED"),
    ):
        api.dns.blocking()
    assert server.connections() == [b""]


@pytest.mark.parametrize(
    "form",
    [
        SOME_PIN,
        f"sha256/{SOME_PIN}",
        f"sha256//{SOME_PIN}",
        base64.b64decode(SOME_PIN).hex(),
        base64.b64decode(SOME_PIN).hex(":").upper(),
    ],
)
def test_pins_in_every_form(form: str) -> None:
    assert normal_pin(form) == SOME_PIN


@pytest.mark.parametrize("pin", ["", "abc", "sha256/AAAA", "x" * 44])
def test_bad_pins_are_refused(pin: str) -> None:
    with pytest.raises(ValueError, match="Not a SHA-256 key pin"):
        pihole_key(pin)


def test_expiry(tls_files: Path) -> None:
    expires = x509.load_der_x509_certificate(der(tls_files / "pihole.pem")).not_valid_after_utc
    assert expiry(der(tls_files / "pihole.pem")) == expires.date().isoformat()
    assert expiry(b"\x30\x03\x02\x01\x00") == "unknown"


@pytest.mark.parametrize("data", [b"", b"\x30\x05\x30\x03", b"\x30\x02\x30\x00"])
def test_key_pin_refuses_what_isnt_a_certificate(data: bytes) -> None:
    with pytest.raises(ValueError, match="certificate"):
        key_pin(data)


def _self_signed(*extensions: x509.ExtensionType, name: str | None = "impostor") -> bytes:
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)] if name else [])
    now = datetime.now(UTC)
    builder = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(1)
        .not_valid_before(now)
        .not_valid_after(now + timedelta(days=1))
    )
    for extension in extensions:
        builder = builder.add_extension(extension, critical=False)
    return builder.sign(key, hashes.SHA256()).public_bytes(Encoding.DER)


def test_the_pi_holes_key_in_an_extension_doesnt_take_its_pin(tls_files: Path, pin: str) -> None:
    pihole = x509.load_der_x509_certificate(der(tls_files / "pihole.pem")).public_key()
    spki = pihole.public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
    planted = _self_signed(x509.UnrecognizedExtension(x509.ObjectIdentifier("1.3.6.1.4.1.55555.1"), spki))
    assert key_pin(planted) != pin


def test_common_name_of_a_certificate_without_one() -> None:
    assert common_name(_self_signed(name=None)) == "unknown"
    assert common_name(_self_signed()) == "impostor"


def test_key_pin_of_a_key_cryptography_cant_read(monkeypatch: pytest.MonkeyPatch) -> None:
    class Unreadable:
        def public_key(self) -> None:
            raise UnsupportedAlgorithm("an unknown key")

    monkeypatch.setattr(gravitywell._tls, "_certificate", lambda _: Unreadable())  # pyright: ignore[reportPrivateUsage]
    with pytest.raises(ValueError, match="Can't read the certificate's key: an unknown key"):
        key_pin(b"")


def test_trust_fetches_the_certificate_and_sends_nothing(tls_server: StartServer, tls_files: Path) -> None:
    server = tls_server("pihole.pem", "pihole.key")

    assert fetch_certificate("127.0.0.1", server.port) == der(tls_files / "pihole.pem")
    assert server.connections() == [b""]


def test_common_name_of_what_isnt_a_certificate() -> None:
    assert common_name(b"") == "unknown"


def test_a_pi_hole_that_sends_no_certificate_is_refused(pin: str) -> None:
    with pytest.raises(ssl.SSLCertVerificationError, match="The Pi-hole sent no certificate."):
        _check(None, pin)
