"""Where the `gravitywell` subcommands get their Pi-holes: `PiHoles`.

The root command puts a `PiHoles` on click's context, from its options, and a
subcommand takes it with `@pass_pi_holes`:

    @click.command()
    @pass_pi_holes
    def mcp_command(pi_holes: PiHoles) -> None:
        api, others = pi_holes.for_server()
        ...

It reads nothing until a subcommand asks, so `setup` and `--help` work with
nothing saved, and it says what's wrong, as a click error, for every
subcommand alike.
"""

from collections.abc import Callable
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

import click

from gravitywell import AsyncPiHole, PiHoleAuth
from gravitywell._config import (
    CONFIG_FILE,
    CREDENTIALS_FILE,
    SavedPiHole,
    default_dir,
    load_saved,
)
from gravitywell.config import PiHoleConfig, PiHoleConfigs, load_config, load_env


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

    They're the caller's to close, as an MCP server closes its own when it
    stops.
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

    def saved(self) -> list[SavedPiHole]:
        """Read the saved Pi-holes as written, for a subcommand to change.

        Raises:
            click.UsageError: With nothing saved, or with --env or --env-file.
            click.ClickException: If a saved file is missing or wrong.
        """
        directory = self.directory
        return _load_saved(directory, lambda: load_saved(directory=directory))

    def for_server(self, name: str | None = None) -> tuple[AsyncPiHole, list[AsyncPiHole]]:
        """Return async clients: the one to serve, and the others to add.

        Without a name, they're the first Pi-hole, and the rest. The one
        `name` chooses is served alone. The caller closes them all.

        Raises:
            click.UsageError: If there's none of that name.
        """
        configs = self._configs
        if name is None:
            api, *others = [_async_client(config) for config in configs]
            return api, others
        if name not in configs:
            names = ", ".join(config.name for config in configs)
            raise click.UsageError(f"No Pi-hole is named {name}: there's {names}. {self._how_to_add(name)}")
        return _async_client(configs[name]), []

    def _how_to_add(self, name: str) -> str:
        """How to add a Pi-hole of that name, for messages."""
        if self._source.from_env:
            return "PIHOLE_SECONDARY_URL and PIHOLE_SECONDARY_PASSWORD name the secondary."
        return f"Save it with `gravitywell setup --pihole {name}`."

    @cached_property
    def _configs(self) -> PiHoleConfigs:
        """The Pi-holes, from the environment or the saved files, read once."""
        if self._source.from_env:
            try:
                return load_env(env_file=self._source.env_file)
            except ValueError as error:
                raise click.UsageError(str(error)) from error
            except OSError as error:
                raise click.UsageError(f"Can't read {error.filename}: {error.strerror}.") from error
        directory = self.directory
        return _load_saved(directory, lambda: load_config(directory=directory))


pass_pi_holes = click.make_pass_decorator(PiHoles)


def _command() -> str:
    """Return the running command's name, such as `gravitywell trust`."""
    return click.get_current_context().command_path


def _async_client(config: PiHoleConfig) -> AsyncPiHole:
    return AsyncPiHole(config.url, auth=PiHoleAuth(config.password), name=config.name, verify=config.verify)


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
