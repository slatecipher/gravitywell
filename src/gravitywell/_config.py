"""The Pi-holes to connect to: saved in files, or named by the environment.

Any number are saved in two files, as AWS splits `config` from
`credentials`:

- `config.toml`: a section for each, whose heading is its name, with a
  required `url`, `http` or `https` with a host, and either `verify` or
  `key_pin`. `verify` is `true`, `false`, or a CA file relative to the folder.
  A misspelled key fails. The first section is the one `gravitywell mcp`
  serves.
- A name is what TOML takes without quotes. `[pi.hole]` would be a `hole`
  section inside `pi`.
- `credentials.toml`: a section of the same name for each, with its
  `password`.

The folder is `directory=`, else `$GRAVITYWELL_CONFIG_DIR`, else
`$XDG_CONFIG_HOME/gravitywell` when it's absolute, else
`~/.config/gravitywell`.

- `load_env()` reads the environment, for scripts and for `gravitywell --env`,
  and `load_config()` never does, so the two never mix. Both raise only
  `FileNotFoundError` or `ValueError`, naming the file or the variable.
- `load_env()` takes an empty variable as not set, as Docker Compose and apps'
  settings pass those left out, but for a password: a Pi-hole can have none.
- By choice, `load_config()` doesn't check who can read `credentials.toml`.
- Both keep Python's strict certificate checks, so on Python 3.13+ a CA without
  a key usage extension, such as a Pi-hole's own, fails.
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
import re
import ssl
import tomllib
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

import tomli_w
from dotenv import dotenv_values
from httpx2 import URL, InvalidURL

from gravitywell._tls import normal_pin, pihole_key

CONFIG_FILE = "config.toml"
CREDENTIALS_FILE = "credentials.toml"
_NAME = re.compile(r"[A-Za-z0-9_-]+")
NAME_RULE = "use letters, digits, - and _, such as upstairs."
# The variable that chooses the folder, before `$XDG_CONFIG_HOME`.
CONFIG_DIR_VARIABLE = "GRAVITYWELL_CONFIG_DIR"
_HEADER = "# The Pi-holes gravitywell loads. Their passwords are in credentials.toml.\n"
_CREDENTIALS_HEADER = "# The passwords of the Pi-holes in config.toml. Keep this file to yourself.\n"


@dataclass(frozen=True)
class _PiHole:
    """The fields a Pi-hole has both on disk and ready to connect to."""

    name: str
    url: str
    password: str = field(repr=False)


@dataclass(frozen=True)
class PiHoleConfig(_PiHole):
    """A Pi-hole from the saved files or the environment, ready to connect to.

    Attributes:
        name: Its section's heading, such as `upstairs`, or from the
            environment, `primary` or `secondary`. Pass it as a client's
            `name=`.
        url: The Pi-hole's URL, such as `http://pi.hole`.
        password: Its application password, left out of the `repr`.
        verify: How to check its HTTPS certificate, for a client's `verify=`:
            `True`, `False`, or an `ssl.SSLContext` that trusts the key pin or
            the CA file given for it.
    """

    verify: ssl.SSLContext | bool


@dataclass(frozen=True)
class KeyPin:
    """A Pi-hole's key pin, which `save_config()` saves as `key_pin`."""

    pin: str


@dataclass(frozen=True)
class SavedPiHole(_PiHole):
    """A Pi-hole to save: its name, URL, password and certificate check.

    `verify` is `True`, `False`, a CA file, which `load_config()` reads
    relative to the folder when the path is relative, or a `KeyPin`, saved as
    `key_pin` in place of `verify`.
    """

    verify: bool | Path | KeyPin


@dataclass(frozen=True)
class PiHoleConfigs:
    """The Pi-holes `load_config()` or `load_env()` loads.

    `configs["upstairs"]` is the one of that name, or raises `KeyError`.
    Iterating over it yields each Pi-hole, in the file's order, `len()` counts
    them, and `"upstairs" in configs` says whether there's one of that name.

    Attributes:
        piholes: Each Pi-hole, at least one, in the file's order.
    """

    piholes: tuple[PiHoleConfig, ...]

    def __iter__(self) -> Iterator[PiHoleConfig]:
        """Yield each Pi-hole, in the file's order."""
        return iter(self.piholes)

    def __len__(self) -> int:
        """Count the Pi-holes."""
        return len(self.piholes)

    def __getitem__(self, name: str) -> PiHoleConfig:
        """Return the Pi-hole of that name, or raise `KeyError`."""
        for pi_hole in self.piholes:
            if pi_hole.name == name:
                return pi_hole
        names = ", ".join(pi_hole.name for pi_hole in self.piholes)
        raise KeyError(f"No Pi-hole is named {name}: there's {names}.")

    # Without it, `in` would compare a name with each config, and find none.
    def __contains__(self, name: object) -> bool:
        """Say whether there's a Pi-hole of that name."""
        return any(pi_hole.name == name for pi_hole in self.piholes)


def load_config(*, directory: Path | None = None) -> PiHoleConfigs:
    """Load the saved Pi-holes, however many there are.

    It reads each Pi-hole's URL and certificate check from `config.toml`, and
    its password from the section of the same name in `credentials.toml`, in
    `directory`, or else in `$GRAVITYWELL_CONFIG_DIR`,
    `$XDG_CONFIG_HOME/gravitywell` or `~/.config/gravitywell`, the first set.
    It reads only those files: `PIHOLE_URL` and `PIHOLE_PASSWORD` in the
    environment don't count, as they're for `load_env()`. A Pi-hole with a
    wrong value raises, rather than being skipped.

    Args:
        directory: The folder of the saved files, in place of the default.

    Raises:
        FileNotFoundError: If `config.toml`, `credentials.toml` or a CA file is
            missing.
        ValueError: If `config.toml` or `credentials.toml` isn't valid TOML,
            `config.toml` has no Pi-hole or has a wrong value, a Pi-hole has no
            password, or a CA file holds no certificate. A Pi-hole's section
            has `verify` or `key_pin`, not both, and its name holds only
            letters, digits, `-` and `_`.
    """
    directory = directory or default_dir()
    saved = load_saved(directory=directory)

    def ready(pi_hole: SavedPiHole) -> PiHoleConfig:
        if isinstance(pi_hole.verify, KeyPin):
            return PiHoleConfig(pi_hole.name, pi_hole.url, pi_hole.password, pihole_key(pi_hole.verify.pin))
        if isinstance(pi_hole.verify, Path):
            # A relative path is relative to the folder of the saved files.
            context = ssl_context(directory / pi_hole.verify.expanduser())
            return PiHoleConfig(pi_hole.name, pi_hole.url, pi_hole.password, context)
        return PiHoleConfig(pi_hole.name, pi_hole.url, pi_hole.password, pi_hole.verify)

    return PiHoleConfigs(tuple(ready(pi_hole) for pi_hole in saved))


def load_env(*, env_file: Path | str | None = None) -> PiHoleConfigs:
    """Load the Pi-holes the environment names, as `gravitywell --env` does.

    The primary comes from `PIHOLE_URL` and `PIHOLE_PASSWORD`, with
    `PIHOLE_KEY_PIN` or `PIHOLE_VERIFY` for its HTTPS certificate. The
    secondary comes from the same variables with `PIHOLE_SECONDARY_`, and is
    left out only when none of those has a value: one half set raises, rather
    than being skipped. They're named `primary` and `secondary`. For more than
    two, save them, and use `load_config()`. An empty variable counts as not
    set, but a password may be empty, for a Pi-hole without one. It never reads
    the saved files.

    Args:
        env_file: A `.env` file to read the variables from too. Those already
            set win over the file's, whose values are read as written, without
            `${...}` expansion. The environment stays as it was.

    Raises:
        FileNotFoundError: If `env_file` or a CA file is missing.
        ValueError: If a variable is missing or wrong, naming it, or a CA file
            holds no certificate.
    """
    from_file: dict[str, str | None] = {}
    if env_file is not None:
        # Opened here, as python-dotenv takes a missing file for an empty one.
        with Path(env_file).open(encoding="utf-8") as file:
            from_file = dotenv_values(stream=file, interpolate=False)

    def variable(name: str) -> str | None:
        values = (os.environ.get(name), from_file.get(name))
        may_be_empty = name.endswith("PASSWORD")
        return next((value for value in values if value or (value is not None and may_be_empty)), None)

    primary = _named_by(variable, "primary", "PIHOLE_", "Pi-hole")
    names = ("URL", "PASSWORD", "KEY_PIN", "VERIFY")
    if not any(variable(f"PIHOLE_SECONDARY_{name}") for name in names):
        return PiHoleConfigs((primary,))
    return PiHoleConfigs((primary, _named_by(variable, "secondary", "PIHOLE_SECONDARY_", "secondary Pi-hole")))


def _named_by(variable: Callable[[str], str | None], name: str, prefix: str, pi_hole: str) -> PiHoleConfig:
    """Read a Pi-hole from the variables that start with `prefix`.

    `pi_hole` is what to call it in a message.

    Raises:
        FileNotFoundError: If its CA file is missing.
        ValueError: If a variable is missing or wrong, naming it.
    """
    url = variable(f"{prefix}URL")
    if url is None:
        raise ValueError(f"Set {prefix}URL to the {pi_hole}'s URL, such as http://pi.hole.")
    if not is_valid_url(url):
        raise ValueError(f"{prefix}URL must be an http:// or https:// URL, such as http://pi.hole.")
    password = variable(f"{prefix}PASSWORD")
    if password is None:
        raise ValueError(f"Set {prefix}PASSWORD to the {pi_hole}'s application password.")
    pin = variable(f"{prefix}KEY_PIN")
    if pin is None:
        return PiHoleConfig(name, url, password, _verify_from(f"{prefix}VERIFY", variable(f"{prefix}VERIFY") or ""))
    if variable(f"{prefix}VERIFY") is not None:
        raise ValueError(f"Set {prefix}KEY_PIN or {prefix}VERIFY, not both.")
    try:
        return PiHoleConfig(name, url, password, pihole_key(pin))
    except ValueError as error:
        raise ValueError(f"{prefix}KEY_PIN: {error}") from error


def _verify_from(name: str, value: str) -> ssl.SSLContext | bool:
    """Read a `VERIFY` variable: `true`, `false`, or a CA file."""
    if value.lower() in ("", "1", "true", "yes"):
        return True
    if value.lower() in ("0", "false", "no"):
        return False
    try:
        return ssl_context(Path(value).expanduser())
    except ValueError as error:
        raise ValueError(f"{name}: {error}") from error
    except OSError as error:
        raise OSError(error.errno, f"{error.strerror} ({name})", error.filename) from error


def load_saved(*, directory: Path | None = None) -> list[SavedPiHole]:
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

    def pi_hole(name: str) -> SavedPiHole:
        settings = _section(config, name)
        if settings is None:
            raise ValueError(f"{name} in {config_file} must be a section for a Pi-hole, [{name}].")
        if not is_valid_name(name):
            raise ValueError(f"{name!r} in {config_file} isn't a name for a Pi-hole: {NAME_RULE}")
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
        return SavedPiHole(name, url, password, check)

    if not config:
        raise ValueError(f"{config_file} has no Pi-hole: add a section for each, such as [upstairs].")
    return [pi_hole(name) for name in config]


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


def save_config(pi_holes: Sequence[SavedPiHole], *, directory: Path | None = None) -> None:
    """Save the Pi-holes, in their order, in place of any saved before.

    It writes `config.toml` and `credentials.toml` in `directory`, or else
    `default_dir()`, as `load_config()` reads them. It creates the folder if
    need be, readable only by you, and writes the files the same way, each
    replaced in one step, so none is ever half-written.
    """
    directory = directory or default_dir()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    # The passwords first, so config.toml never names a Pi-hole without one.
    credentials = {pi_hole.name: {"password": pi_hole.password} for pi_hole in pi_holes}
    _write_private(directory / CREDENTIALS_FILE, f"{_CREDENTIALS_HEADER}\n{tomli_w.dumps(credentials)}")
    config = {pi_hole.name: {"url": pi_hole.url, **_check(pi_hole.verify)} for pi_hole in pi_holes}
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


def is_valid_name(name: str) -> bool:
    return _NAME.fullmatch(name) is not None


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
