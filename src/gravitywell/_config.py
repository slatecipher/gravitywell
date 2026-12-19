"""Saved Pi-holes: where they're kept, and loading and saving them.

A primary and an optional secondary are saved in two files, as AWS splits
`config` from `credentials`, so more Pi-holes would be more sections:

- `config.toml`: a section for each, with a required `url`, `http` or
  `https` with a host, and either `verify` or `key_pin`. `verify` is `true`,
  `false`, or a CA file relative to the folder. A misspelled key fails.
- `credentials.toml`: a section of the same name for each, with its
  `password`.

The folder is `directory=`, else `$GRAVITYWELL_CONFIG_DIR`, else
`$XDG_CONFIG_HOME/gravitywell` when it's absolute, else
`~/.config/gravitywell`.

- `load_config()` never reads the environment, and raises only
  `FileNotFoundError` or `ValueError`, naming the file.
- By choice, it doesn't check who can read `credentials.toml`. It keeps
  Python's strict certificate checks, so on Python 3.13+ a CA without a key
  usage extension, such as a Pi-hole's own, fails.
- `save_config()`, for `setup`, creates the folder `700` and writes each file
  `600`, replacing it in one step, `credentials.toml` first.
- A `SavedPiHole`'s `verify` is as on disk: a `bool`, a CA file's `Path` or a
  `KeyPin`. A `PiHoleConfig`'s is ready for a client, and an SSL context can't
  give back its path. Neither extends the other, so pyright refuses one where
  the other belongs.
- 0.7's `primary.env` and `secondary.env` aren't read, checked for or removed:
  a clean break. Only the CLI's error for a missing `credentials.toml`
  mentions them.
"""

import os
import ssl
import tomllib
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, cast

import tomli_w
from httpx2 import URL, InvalidURL

from gravitywell._tls import normal_pin, pihole_key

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
            `True`, `False`, or an `ssl.SSLContext` that trusts the key pin or
            the CA file saved for it.
    """

    verify: ssl.SSLContext | bool


@dataclass(frozen=True)
class KeyPin:
    """A Pi-hole's key pin, which `save_config()` saves as `key_pin`."""

    pin: str


@dataclass(frozen=True)
class SavedPiHole(_PiHole):
    """A Pi-hole to save: its URL, password and certificate check.

    `verify` is `True`, `False`, a CA file, which `load_config()` reads
    relative to the folder when the path is relative, or a `KeyPin`, saved as
    `key_pin` in place of `verify`.
    """

    verify: bool | Path | KeyPin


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
class SavedPiHoles:
    """The saved Pi-holes as written, for `setup` and `trust` to change."""

    primary: SavedPiHole
    secondary: SavedPiHole | None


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
            Pi-hole has no password, or a CA file holds no certificate. A
            Pi-hole's section has `verify` or `key_pin`, not both.
    """
    directory = directory or default_dir()
    saved = load_saved(directory=directory)

    def ready(pi_hole: SavedPiHole) -> PiHoleConfig:
        if isinstance(pi_hole.verify, KeyPin):
            return PiHoleConfig(pi_hole.url, pi_hole.password, pihole_key(pi_hole.verify.pin))
        if isinstance(pi_hole.verify, Path):
            # A relative path is relative to the folder of the saved files.
            context = ssl_context(directory / pi_hole.verify.expanduser())
            return PiHoleConfig(pi_hole.url, pi_hole.password, context)
        return PiHoleConfig(pi_hole.url, pi_hole.password, pi_hole.verify)

    return PiHoleConfigs(ready(saved.primary), None if saved.secondary is None else ready(saved.secondary))


def load_saved(*, directory: Path | None = None) -> SavedPiHoles:
    """Read the saved Pi-holes as written, checked as `load_config()` checks.

    A CA file is left as its path, unread, so writing them back with
    `save_config()` changes nothing.

    Raises:
        FileNotFoundError: If `config.toml` or `credentials.toml` is missing.
        ValueError: As `load_config()` raises it.
    """
    directory = directory or default_dir()
    config_file = directory / CONFIG_FILE
    credentials_file = directory / CREDENTIALS_FILE
    config = _load_toml(config_file)
    credentials = _load_toml(credentials_file)

    def pi_hole(name: PiHoleName) -> SavedPiHole:
        settings = _section(config, name)
        if settings is None:
            raise ValueError(f"{config_file} has no [{name}] Pi-hole.")
        url = settings.get("url")
        if not isinstance(url, str) or not is_valid_url(url):
            raise ValueError(
                f'url in [{name}] of {config_file} must be an http:// or https:// URL, such as "http://pi.hole".'
            )
        check = _certificate_check(settings, f"[{name}] of {config_file}")
        # An empty password is for a Pi-hole that has none.
        password = (_section(credentials, name) or {}).get("password")
        if not isinstance(password, str):
            raise ValueError(f'password in [{name}] of {credentials_file} must be set, such as password = "...".')
        return SavedPiHole(url, password, check)

    primary = pi_hole("primary")
    secondary = pi_hole("secondary") if "secondary" in config else None
    return SavedPiHoles(primary, secondary)


def _certificate_check(settings: dict[str, object], where: str) -> bool | Path | KeyPin:
    """Read a section's `verify` or `key_pin`, as written.

    Raises:
        ValueError: If it has neither or both, or a wrong value.
    """
    verify, pin = settings.get("verify"), settings.get("key_pin")
    if (verify is None) == (pin is None):
        raise ValueError(
            f"{where} needs one of verify (true, false, or a CA file's path) and key_pin, which "
            "`gravitywell trust HOST` prints."
        )
    if pin is not None:
        if not isinstance(pin, str):
            raise ValueError(f"key_pin in {where} must be a string.")
        try:
            normal_pin(pin)
        except ValueError as error:
            raise ValueError(f"key_pin in {where}: {error}") from None
        return KeyPin(pin)
    if isinstance(verify, bool):
        return verify
    if not isinstance(verify, str) or verify == "":
        raise ValueError(f"verify in {where} must be true, false, or a CA file's path.")
    return Path(verify)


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
    config = {name: {"url": pi_hole.url, **_check(pi_hole.verify)} for name, pi_hole in pi_holes.items()}
    _write_private(directory / CONFIG_FILE, f"{_HEADER}\n{tomli_w.dumps(config)}")


def _check(verify: bool | Path | KeyPin) -> dict[str, bool | str]:
    if isinstance(verify, KeyPin):
        return {"key_pin": verify.pin}
    # TOML has no path type.
    return {"verify": verify if isinstance(verify, bool) else str(verify)}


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
