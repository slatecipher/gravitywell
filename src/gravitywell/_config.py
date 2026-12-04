"""Saved Pi-holes: where they're kept, and loading and saving them."""

import json
import os
import ssl
import tomllib
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, cast

from dotenv import dotenv_values
from httpx2 import URL, InvalidURL

type PiHoleName = Literal["primary", "secondary"]

CONFIG_FILE = "config.toml"
# The name of the variable, not a password.
_PASSWORD_VARIABLE = "PIHOLE_PASSWORD"  # noqa: S105
_HEADER = "# The Pi-holes gravitywell loads. Each one's password is in its own .env file.\n"


@dataclass(frozen=True)
class _PiHole:
    """The fields a Pi-hole has both on disk and ready to connect to."""

    url: str
    password: str = field(repr=False)


@dataclass(frozen=True)
class PiHoleConfig(_PiHole):
    """A saved Pi-hole, ready to connect to.

    Attributes:
        url: The Pi-hole's URL, such as `http://pi.hole`.
        password: Its application password, left out of the `repr`.
        verify: How to check its HTTPS certificate, for a client's `verify=`:
            `True`, `False`, or an `ssl.SSLContext` that trusts the CA file
            saved for it.
    """

    verify: ssl.SSLContext | bool


@dataclass(frozen=True)
class PiHoleConfigs:
    """The saved Pi-holes, ready to connect to.

    Iterating over it yields the primary, then the secondary if one is saved.

    Attributes:
        primary: The primary Pi-hole.
        secondary: The secondary Pi-hole, or `None` if none is saved.
    """

    primary: PiHoleConfig
    secondary: PiHoleConfig | None

    def __iter__(self) -> Iterator[PiHoleConfig]:
        """Yield the primary, then the secondary if one is saved."""
        yield self.primary
        if self.secondary is not None:
            yield self.secondary


@dataclass(frozen=True)
class SavedPiHole(_PiHole):
    """A Pi-hole to save: its URL, password and certificate check.

    `verify` is `True`, `False`, or a CA file, which `load_config()` reads
    relative to the folder when the path is relative.
    """

    verify: bool | Path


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
    config_file = directory / CONFIG_FILE
    return _pi_hole(directory, config_file, _load_config(config_file), pihole)


def load_configs() -> PiHoleConfigs:
    """Load every saved Pi-hole: the primary, and the secondary if there is one.

    It reads the same files as `load_config()`, and checks them the same way,
    reading `config.toml` once. The secondary is `None` only when
    `config.toml` has no `[secondary]` section: one with a wrong value raises,
    rather than being skipped.

    Raises:
        FileNotFoundError: If `config.toml`, a Pi-hole's `.env` file or its CA
            file is missing.
        ValueError: If `config.toml` isn't valid TOML, has no `[primary]`
            section, or has a wrong value, a `.env` file doesn't set
            `PIHOLE_PASSWORD`, or a CA file holds no certificate.
    """
    directory = default_dir()
    config_file = directory / CONFIG_FILE
    config = _load_config(config_file)
    primary = _pi_hole(directory, config_file, config, "primary")
    secondary = _pi_hole(directory, config_file, config, "secondary") if "secondary" in config else None
    return PiHoleConfigs(primary, secondary)


def _pi_hole(directory: Path, config_file: Path, config: dict[str, Any], pihole: PiHoleName) -> PiHoleConfig:
    """Build one saved Pi-hole's config from its section of `config.toml`.

    It checks the section's `url` and `verify`, reads the password from the
    Pi-hole's `.env` file in `directory`, the folder `config_file` is in, and
    loads a CA file `verify` names, relative to that folder. `config_file` is
    only for error messages: `config` is the file, already parsed. It raises
    `ValueError` for a missing section or a wrong value, and `OSError`, such as
    `FileNotFoundError`, for a `.env` or CA file it can't read.
    """
    section: object = config.get(pihole)
    if not isinstance(section, dict):
        raise ValueError(f"{config_file} has no [{pihole}] Pi-hole.")
    settings = cast("dict[str, object]", section)
    url = settings.get("url")
    if not isinstance(url, str) or not is_valid_url(url):
        raise ValueError(
            f'url in [{pihole}] of {config_file} must be an http:// or https:// URL, such as "http://pi.hole".'
        )
    verify = settings.get("verify")
    if not isinstance(verify, bool | str) or verify == "":
        raise ValueError(f"verify in [{pihole}] of {config_file} must be true, false, or a CA file's path.")

    password = _password(env_file(directory, pihole))
    if isinstance(verify, str):
        # A relative path is relative to the folder `config.toml` is in.
        return PiHoleConfig(url, password, ssl_context(directory / Path(verify).expanduser()))
    return PiHoleConfig(url, password, verify)


def save_config(primary: SavedPiHole, secondary: SavedPiHole | None = None) -> None:
    """Save the Pi-holes, in place of any saved before.

    It writes `config.toml` and each Pi-hole's `.env` file in `default_dir()`,
    as `load_config()` reads them. It creates the folder if need be, readable
    only by you, and writes the files the same way, each replaced in one step,
    so none is ever half-written. Without a secondary, it removes
    `secondary.env`, so no password stays behind.
    """
    directory = default_dir()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    pi_holes = dict(_named(primary, secondary))
    # The passwords first, so config.toml never names a Pi-hole without one.
    for name, pi_hole in pi_holes.items():
        _write_private(env_file(directory, name), f"{_PASSWORD_VARIABLE}={_env_value(pi_hole.password)}\n")
    sections = "".join(_section(name, pi_hole) for name, pi_hole in pi_holes.items())
    _write_private(directory / CONFIG_FILE, _HEADER + sections)
    if secondary is None:
        env_file(directory, "secondary").unlink(missing_ok=True)


def default_dir() -> Path:
    """Return the folder saved Pi-holes are in."""
    # The XDG Base Directory spec ignores an empty or relative path.
    base = os.environ.get("XDG_CONFIG_HOME", "")
    if not os.path.isabs(base):
        return Path.home() / ".config" / "gravitywell"
    return Path(base) / "gravitywell"


def env_file(directory: Path, name: PiHoleName) -> Path:
    """Return the file that holds a saved Pi-hole's password."""
    return directory / f"{name}.env"


def _load_config(config_file: Path) -> dict[str, Any]:
    with config_file.open("rb") as file:
        try:
            return tomllib.load(file)
        except tomllib.TOMLDecodeError as error:
            raise ValueError(f"{config_file} isn't valid TOML: {error}") from error


def is_valid_url(url: str) -> bool:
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


def ssl_context(ca_file: Path) -> ssl.SSLContext:
    try:
        return ssl.create_default_context(cafile=ca_file)
    except ssl.SSLError as error:
        raise ValueError(f"Can't load the CA file {ca_file}: {error.reason}.") from error
    except OSError as error:
        # The ssl module's errors don't name the file. OSError picks the
        # subclass by errno, such as FileNotFoundError.
        raise OSError(error.errno, error.strerror, str(ca_file)) from error


def _named(primary: SavedPiHole, secondary: SavedPiHole | None) -> Iterator[tuple[PiHoleName, SavedPiHole]]:
    yield "primary", primary
    if secondary is not None:
        yield "secondary", secondary


def _section(name: PiHoleName, pi_hole: SavedPiHole) -> str:
    if isinstance(pi_hole.verify, bool):
        verify = "true" if pi_hole.verify else "false"
    else:
        verify = _toml_string(str(pi_hole.verify))
    return f"\n[{name}]\nurl = {_toml_string(pi_hole.url)}\nverify = {verify}\n"


def _toml_string(value: str) -> str:
    # JSON's escapes are TOML's, but for DEL, which TOML wants escaped too.
    # Characters past U+FFFF stay as they are: JSON's ASCII-only output would
    # escape them as surrogate pairs, which TOML refuses.
    return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")


def _env_value(value: str) -> str:
    # python-dotenv reads a single-quoted value as written, `$` and `#`
    # included, but for these two escapes.
    escaped = value.replace("\\", "\\\\").replace("'", "\\'")
    return f"'{escaped}'"


def _write_private(path: Path, text: str) -> None:
    """Write a file only its owner can read, replacing `path` in one step.

    It writes a new file, created with those permissions, and renames it over
    `path`, so the file is never half-written, nor readable by others even for
    a moment. A failed write leaves `path` as it was.
    """
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.unlink(missing_ok=True)
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with open(descriptor, "w", encoding="utf-8") as file:
            file.write(text)
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        raise
