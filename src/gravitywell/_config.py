"""Saved Pi-holes: where they're kept, and loading them."""

import os
import ssl
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, cast

from dotenv import dotenv_values
from httpx2 import URL, InvalidURL

type PiHoleName = Literal["primary", "secondary"]

_CONFIG_FILE = "config.toml"
# The name of the variable, not a password.
_PASSWORD_VARIABLE = "PIHOLE_PASSWORD"  # noqa: S105


@dataclass(frozen=True)
class PiHoleConfig:
    """A saved Pi-hole, ready to connect to.

    Attributes:
        url: The Pi-hole's URL, such as `http://pi.hole`.
        password: Its application password, left out of the `repr`.
        verify: How to check its HTTPS certificate, for a client's `verify=`:
            `True`, `False`, or an `ssl.SSLContext` that trusts the CA file
            saved for it.
    """

    url: str
    password: str = field(repr=False)
    verify: ssl.SSLContext | bool


def load_config(pihole: PiHoleName = "primary") -> PiHoleConfig:
    """Load a saved Pi-hole.

    It reads the Pi-hole's URL and certificate check from `config.toml`, and
    its password from `primary.env` or `secondary.env`, in
    `$XDG_CONFIG_HOME/gravitywell`, else `~/.config/gravitywell`. It reads only
    those files: `PIHOLE_URL` and `PIHOLE_PASSWORD` in the environment don't
    count.

    Args:
        pihole: Which saved Pi-hole to load.

    Raises:
        FileNotFoundError: If `config.toml`, the Pi-hole's `.env` file or its
            CA file is missing.
        ValueError: If `config.toml` isn't valid TOML, has no section for the
            Pi-hole, such as `[secondary]`, or has a wrong value in it, the
            `.env` file doesn't set `PIHOLE_PASSWORD`, or the CA file holds no
            certificate.
    """
    directory = default_dir()
    config_file = directory / _CONFIG_FILE
    config = _load_config(config_file)

    section: object = config.get(pihole)
    if not isinstance(section, dict):
        raise ValueError(f"{config_file} has no [{pihole}] Pi-hole.")
    settings = cast("dict[str, object]", section)
    url = settings.get("url")
    if not isinstance(url, str) or not _is_valid_url(url):
        raise ValueError(
            f'url in [{pihole}] of {config_file} must be an http:// or https:// URL, such as "http://pi.hole".'
        )
    verify = settings.get("verify")
    if not isinstance(verify, bool | str) or verify == "":
        raise ValueError(f"verify in [{pihole}] of {config_file} must be true, false, or a CA file's path.")

    password = _password(directory / f"{pihole}.env")
    if isinstance(verify, str):
        # A relative path is relative to the folder `config.toml` is in.
        return PiHoleConfig(url, password, _ssl_context(directory / Path(verify).expanduser()))
    return PiHoleConfig(url, password, verify)


def default_dir() -> Path:
    """Return the folder saved Pi-holes are in."""
    # The XDG Base Directory spec ignores an empty or relative path.
    base = os.environ.get("XDG_CONFIG_HOME", "")
    if not os.path.isabs(base):
        return Path.home() / ".config" / "gravitywell"
    return Path(base) / "gravitywell"


def _load_config(config_file: Path) -> dict[str, Any]:
    with config_file.open("rb") as file:
        try:
            return tomllib.load(file)
        except tomllib.TOMLDecodeError as error:
            raise ValueError(f"{config_file} isn't valid TOML: {error}") from error


def _is_valid_url(url: str) -> bool:
    # Parsed as the client parses it, which lowercases the scheme.
    try:
        parsed = URL(url)
    except InvalidURL:
        return False
    return parsed.scheme in ("http", "https") and bool(parsed.host)


def _password(env_file: Path) -> str:
    # Opened here, as `dotenv_values` reads a missing file as an empty one.
    # Values are read as written, without `${...}` expansion, so a password
    # with a `$` in it stays intact.
    with env_file.open(encoding="utf-8") as stream:
        password = dotenv_values(stream=stream, interpolate=False).get(_PASSWORD_VARIABLE)
    if password is None:
        raise ValueError(f"{env_file} doesn't set {_PASSWORD_VARIABLE}.")
    return password


def _ssl_context(ca_file: Path) -> ssl.SSLContext:
    try:
        return ssl.create_default_context(cafile=ca_file)
    except ssl.SSLError as error:
        raise ValueError(f"Can't load the CA file {ca_file}: {error.reason}.") from error
    except OSError as error:
        # The ssl module's errors don't name the file. OSError picks the
        # subclass by errno, such as FileNotFoundError.
        raise OSError(error.errno, error.strerror, str(ca_file)) from error
