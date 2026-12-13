"""Saved Pi-holes: where they're kept, and loading and saving them."""

import os
import ssl
import tomllib
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, cast

import tomli_w
from httpx2 import URL, InvalidURL

type PiHoleName = Literal["primary", "secondary"]

CONFIG_FILE = "config.toml"
CREDENTIALS_FILE = "credentials.toml"
# The variable that chooses the folder, before `$XDG_CONFIG_HOME`.
CONFIG_DIR_VARIABLE = "GRAVITYWELL_CONFIG_DIR"
_HEADER = "# The Pi-holes gravitywell loads. Their passwords are in credentials.toml.\n"
_CREDENTIALS_HEADER = "# The passwords of the Pi-holes in config.toml. Keep this file to yourself.\n"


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
class SavedPiHole(_PiHole):
    """A Pi-hole to save: its URL, password and certificate check.

    `verify` is `True`, `False`, or a CA file, which `load_config()` reads
    relative to the folder when the path is relative.
    """

    verify: bool | Path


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


def load_config(*, directory: Path | None = None) -> PiHoleConfigs:
    """Load the saved Pi-holes: the primary, and the secondary if there is one.

    It reads each Pi-hole's URL and certificate check from `config.toml`, and
    its password from the section of the same name in `credentials.toml`, in
    `directory`, or else in `$GRAVITYWELL_CONFIG_DIR`,
    `$XDG_CONFIG_HOME/gravitywell` or `~/.config/gravitywell`, the first set.
    It reads only those files: `PIHOLE_URL` and `PIHOLE_PASSWORD` in the
    environment don't count. The secondary is `None` only when `config.toml`
    has no `[secondary]` section: one with a wrong value raises, rather than
    being skipped.

    Args:
        directory: The folder of the saved files, in place of the default.

    Raises:
        FileNotFoundError: If `config.toml`, `credentials.toml` or a CA file is
            missing.
        ValueError: If `config.toml` or `credentials.toml` isn't valid TOML,
            `config.toml` has no `[primary]` section or has a wrong value, a
            Pi-hole has no password, or a CA file holds no certificate.
    """
    directory = directory or default_dir()
    config_file = directory / CONFIG_FILE
    credentials_file = directory / CREDENTIALS_FILE
    config = _load_toml(config_file)
    credentials = _load_toml(credentials_file)

    def pi_hole(name: PiHoleName) -> PiHoleConfig:
        settings = _section(config, name)
        if settings is None:
            raise ValueError(f"{config_file} has no [{name}] Pi-hole.")
        url = settings.get("url")
        if not isinstance(url, str) or not is_valid_url(url):
            raise ValueError(
                f'url in [{name}] of {config_file} must be an http:// or https:// URL, such as "http://pi.hole".'
            )
        verify = settings.get("verify")
        if not isinstance(verify, bool | str) or verify == "":
            raise ValueError(f"verify in [{name}] of {config_file} must be true, false, or a CA file's path.")
        # An empty password is for a Pi-hole that has none.
        password = (_section(credentials, name) or {}).get("password")
        if not isinstance(password, str):
            raise ValueError(f'password in [{name}] of {credentials_file} must be set, such as password = "...".')
        if isinstance(verify, str):
            # A relative path is relative to the folder of the saved files.
            return PiHoleConfig(url, password, ssl_context(directory / Path(verify).expanduser()))
        return PiHoleConfig(url, password, verify)

    primary = pi_hole("primary")
    secondary = pi_hole("secondary") if "secondary" in config else None
    return PiHoleConfigs(primary, secondary)


def _section(data: dict[str, Any], name: str) -> dict[str, object] | None:
    """Return the `[name]` section of parsed TOML, or `None` if it has none."""
    section: object = data.get(name)
    # A TOML section's keys are strings, which pyright can't know.
    return cast("dict[str, object]", section) if isinstance(section, dict) else None


def save_config(primary: SavedPiHole, secondary: SavedPiHole | None = None, *, directory: Path | None = None) -> None:
    """Save the Pi-holes, in place of any saved before.

    It writes `config.toml` and `credentials.toml` in `directory`, or else
    `default_dir()`, as `load_config()` reads them. It creates the folder if
    need be, readable only by you, and writes the files the same way, each
    replaced in one step, so none is ever half-written.
    """
    directory = directory or default_dir()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    pi_holes: dict[PiHoleName, SavedPiHole] = {"primary": primary}
    if secondary is not None:
        pi_holes["secondary"] = secondary
    # The passwords first, so config.toml never names a Pi-hole without one.
    credentials = {name: {"password": pi_hole.password} for name, pi_hole in pi_holes.items()}
    _write_private(directory / CREDENTIALS_FILE, f"{_CREDENTIALS_HEADER}\n{tomli_w.dumps(credentials)}")
    config = {name: {"url": pi_hole.url, "verify": _verify(pi_hole.verify)} for name, pi_hole in pi_holes.items()}
    _write_private(directory / CONFIG_FILE, f"{_HEADER}\n{tomli_w.dumps(config)}")


def _verify(verify: bool | Path) -> bool | str:
    # TOML has no path type.
    return verify if isinstance(verify, bool) else str(verify)


def default_dir() -> Path:
    """Return the folder saved Pi-holes are in.

    It's `$GRAVITYWELL_CONFIG_DIR` when that's set, else
    `$XDG_CONFIG_HOME/gravitywell` when that's an absolute path, else
    `~/.config/gravitywell`.
    """
    chosen = os.environ.get(CONFIG_DIR_VARIABLE, "")
    if chosen:
        # As given: a relative path is relative to the working folder.
        return Path(chosen).expanduser()
    # The XDG Base Directory spec ignores an empty or relative path.
    base = os.environ.get("XDG_CONFIG_HOME", "")
    if not os.path.isabs(base):
        return Path.home() / ".config" / "gravitywell"
    return Path(base) / "gravitywell"


def _load_toml(path: Path) -> dict[str, Any]:
    with path.open("rb") as file:
        try:
            return tomllib.load(file)
        except tomllib.TOMLDecodeError as error:
            raise ValueError(f"{path} isn't valid TOML: {error}") from error


def is_valid_url(url: str) -> bool:
    # Parsed as the client parses it, which lowercases the scheme.
    try:
        parsed = URL(url)
    except InvalidURL:
        return False
    return parsed.scheme in ("http", "https") and bool(parsed.host)


def ssl_context(ca_file: Path) -> ssl.SSLContext:
    try:
        return ssl.create_default_context(cafile=ca_file)
    except ssl.SSLError as error:
        raise ValueError(f"Can't load the CA file {ca_file}: {error.reason}.") from error
    except OSError as error:
        # The ssl module's errors don't name the file. OSError picks the
        # subclass by errno, such as FileNotFoundError.
        raise OSError(error.errno, error.strerror, str(ca_file)) from error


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
