"""Where the `gravitywell` subcommands get their Pi-holes: `PiHoles`.

The root command puts a `PiHoles` on click's context, from its options, and a
subcommand takes it with `@pass_pi_holes`:

    @click.command()
    @pass_pi_holes
    def replicate_command(pi_holes: PiHoles) -> None:
        primary, secondary = pi_holes.pair()
        ...

It reads nothing until a subcommand asks, so `setup` and `--help` work with
nothing saved, and it says what's wrong, as a click error, for every
subcommand alike.
"""

import os
import ssl
from collections.abc import Callable
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Literal

import click
from dotenv import dotenv_values

from gravitywell import AsyncPiHole, PiHole, PiHoleAuth
from gravitywell._config import (
    CONFIG_FILE,
    CREDENTIALS_FILE,
    SavedPiHoles,
    default_dir,
    is_valid_url,
    load_saved,
    ssl_context,
)
from gravitywell._tls import pihole_key
from gravitywell.config import PiHoleConfig, PiHoleConfigs, load_config


@dataclass(frozen=True)
class Source:
    """Where the root command's options say the Pi-holes come from.

    Attributes:
        config: The folder of the saved files, or `None` for the default one.
        env: Whether to use the Pi-hole the environment names instead.
        env_file: A `.env` file to read the environment's variables from.
    """

    config: Path | None
    env: bool
    env_file: Path | None

    def __post_init__(self) -> None:
        """Raise `UsageError` if --env or --env-file comes with --config."""
        if self.from_env and self.config is not None:
            raise click.UsageError(f"{self.env_option} names a Pi-hole of its own: leave out --config.")

    @property
    def from_env(self) -> bool:
        """Whether the Pi-hole comes from the environment, not saved files."""
        return self.env or self.env_file is not None

    @property
    def env_option(self) -> str:
        """The option that chose the environment, for messages."""
        return "--env-file" if self.env_file is not None else "--env"


class PiHoles:
    """The Pi-holes the root command's options choose, as ready clients.

    Sync clients close, logging out, when the subcommand ends. Async clients
    are the caller's to close, as an MCP server closes its own when it stops.
    """

    def __init__(self, source: Source) -> None:
        self._source = source

    @property
    def directory(self) -> Path:
        """The folder of the saved files, which `setup` and `token` write.

        Raises:
            click.UsageError: With --env or --env-file, which name no folder.
        """
        if self._source.from_env:
            raise click.UsageError(
                f"{_command()} uses the saved Pi-holes: leave out {self._source.env_option}, or use --config."
            )
        return default_dir() if self._source.config is None else self._source.config

    def saved(self) -> SavedPiHoles:
        """Read the saved Pi-holes as written, for a subcommand to change.

        Raises:
            click.UsageError: With nothing saved, or with --env or --env-file.
            click.ClickException: If a saved file is missing or wrong.
        """
        directory = self.directory
        return _load_saved(directory, lambda: load_saved(directory=directory))

    def primary(self) -> PiHole:
        """Return a client for the primary, or the environment's Pi-hole."""
        client = _client(self._configs.primary)
        return _closed_at_end(client)

    def pair(self) -> tuple[PiHole, PiHole]:
        """Return clients for the primary and the secondary.

        Raises:
            click.UsageError: With --env or --env-file, which name one
                Pi-hole, or if no secondary is saved.
        """
        if self._source.from_env:
            raise click.UsageError(
                f"{_command()} needs a primary and a secondary: {self._source.env_option} names one Pi-hole."
            )
        secondary = self._configs.secondary
        if secondary is None:
            raise click.UsageError(f"{_command()} needs a secondary: save one with `gravitywell setup`.")
        return self.primary(), _closed_at_end(_client(secondary))

    def for_server(self, pihole: Literal["primary", "secondary"]) -> tuple[AsyncPiHole, AsyncPiHole | None]:
        """Return async clients: the Pi-hole to serve, and a replica, if any.

        The second is the secondary when serving the primary and one is saved,
        else `None`: a secondary served alone has nothing to replicate onto.
        The caller closes both.

        Raises:
            click.UsageError: For the secondary with --env or --env-file, or
                with no secondary saved.
        """
        if pihole == "primary":
            configs = self._configs
            replica = None if configs.secondary is None else _async_client(configs.secondary)
            return _async_client(configs.primary), replica
        if self._source.from_env:
            raise click.UsageError(f"--pihole chooses a saved Pi-hole: leave out {self._source.env_option}.")
        secondary = self._configs.secondary
        if secondary is None:
            raise click.UsageError("No secondary is saved: save one with `gravitywell setup`.")
        return _async_client(secondary), None

    @cached_property
    def _configs(self) -> PiHoleConfigs:
        """The Pi-holes, from the environment or the saved files, read once."""
        if self._source.from_env:
            return PiHoleConfigs(_from_environment(self._source.env_file), None)
        directory = self.directory
        return _load_saved(directory, lambda: load_config(directory=directory))


pass_pi_holes = click.make_pass_decorator(PiHoles)


def _command() -> str:
    """Return the running command's name, such as `gravitywell replicate`."""
    return click.get_current_context().command_path


def _closed_at_end(client: PiHole) -> PiHole:
    """Close `client`, logging out, when the subcommand ends."""
    return click.get_current_context().with_resource(client)


def _client(config: PiHoleConfig) -> PiHole:
    return PiHole(config.url, auth=PiHoleAuth(config.password), verify=config.verify)


def _async_client(config: PiHoleConfig) -> AsyncPiHole:
    return AsyncPiHole(config.url, auth=PiHoleAuth(config.password), verify=config.verify)


# For a missing credentials.toml, which gravitywell 0.7 and earlier didn't save.
_NO_CREDENTIALS = (
    " Passwords are saved in credentials.toml now, not in primary.env and secondary.env: run `gravitywell setup` "
    "again, then delete those."
)


def _load_saved[T](directory: Path, load: Callable[[], T]) -> T:
    """Load the saved Pi-holes with `load`, with errors a person can fix.

    With nothing saved, it says how to save a Pi-hole, rather than which file
    is missing. Otherwise, a missing file or a wrong value names the file.
    """
    if not (directory / CONFIG_FILE).exists():
        raise click.UsageError(
            f"No Pi-hole is saved in {directory}: save one with `gravitywell setup`, or use the one PIHOLE_URL "
            "names with `gravitywell --env`."
        )
    try:
        return load()
    except OSError as error:
        message = f"Can't read {error.filename}: {error.strerror}."
        if error.filename == str(directory / CREDENTIALS_FILE):
            message += _NO_CREDENTIALS
        raise click.ClickException(message) from error
    except ValueError as error:
        raise click.ClickException(str(error)) from error


def _from_environment(env_file: Path | None) -> PiHoleConfig:
    """Read the Pi-hole `PIHOLE_URL` names, its password and certificate check.

    Variables set in the environment win over `env_file`'s, whose values are
    read as written, without `${...}` expansion, so a password with a `$` in
    it stays intact. The file doesn't change the environment.
    """
    from_file = {} if env_file is None else dotenv_values(env_file, interpolate=False)

    def variable(name: str) -> str | None:
        value = os.environ.get(name)
        return from_file.get(name) if value is None else value

    url = variable("PIHOLE_URL")
    if url is None:
        raise click.UsageError("Set PIHOLE_URL to the Pi-hole's URL, such as http://pi.hole.")
    if not is_valid_url(url):
        raise click.UsageError("PIHOLE_URL must be an http:// or https:// URL, such as http://pi.hole.")
    password = variable("PIHOLE_PASSWORD")
    if password is None:
        raise click.UsageError("Set PIHOLE_PASSWORD to the Pi-hole's application password.")
    pin = variable("PIHOLE_KEY_PIN")
    if pin is None:
        return PiHoleConfig(url, password, _verify(variable("PIHOLE_VERIFY") or ""))
    if variable("PIHOLE_VERIFY") is not None:
        raise click.UsageError("Set PIHOLE_KEY_PIN or PIHOLE_VERIFY, not both.")
    try:
        return PiHoleConfig(url, password, pihole_key(pin))
    except ValueError as error:
        raise click.UsageError(f"PIHOLE_KEY_PIN: {error}") from error


def _verify(value: str) -> ssl.SSLContext | bool:
    """Read `PIHOLE_VERIFY`: `true`, `false`, or a CA file to check against."""
    if value.lower() in ("", "1", "true", "yes"):
        return True
    if value.lower() in ("0", "false", "no"):
        return False
    try:
        return ssl_context(Path(value).expanduser())
    except ValueError as error:
        raise click.UsageError(f"PIHOLE_VERIFY: {error}") from error
    except OSError as error:
        raise click.UsageError(f"PIHOLE_VERIFY: can't read {error.filename}: {error.strerror}.") from error
