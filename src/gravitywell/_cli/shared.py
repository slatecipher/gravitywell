"""What the `gravitywell` subcommands share: settings, loading and errors."""

from collections.abc import Callable
from typing import Any

import click
from httpx2 import Response

from gravitywell import AsyncPiHole, PiHole, PiHoleAuth
from gravitywell._config import CONFIG_FILE, default_dir
from gravitywell.config import PiHoleConfig

CONTEXT: dict[str, Any] = {"help_option_names": ["-h", "--help"], "max_content_width": 100}
NOTHING_SAVED = "No Pi-hole is saved: save one with `gravitywell setup`."


def load_saved[T](load: Callable[[], T], nothing_saved: str = NOTHING_SAVED) -> T:
    """Load saved Pi-holes, with errors a person at the command line can fix.

    With nothing saved, it says how to save a Pi-hole, rather than which file
    is missing. Otherwise, a missing file or a wrong value names the file.
    """
    if not (default_dir() / CONFIG_FILE).exists():
        raise click.UsageError(nothing_saved)
    try:
        return load()
    except OSError as error:
        raise click.ClickException(f"Can't read {error.filename}: {error.strerror}.") from error
    except ValueError as error:
        raise click.ClickException(str(error)) from error


def split_areas(ctx: click.Context, param: click.Parameter, value: str | None) -> list[str] | None:
    """Read a comma-separated `--areas`."""
    if value is None:
        return None
    return [area.strip() for area in value.split(",") if area.strip()]


def pi_hole(config: PiHoleConfig) -> PiHole:
    return PiHole(config.url, auth=PiHoleAuth(config.password), verify=config.verify)


def async_pi_hole(config: PiHoleConfig) -> AsyncPiHole:
    return AsyncPiHole(config.url, auth=PiHoleAuth(config.password), verify=config.verify)


def reason(response: Response) -> str:
    """Return the Pi-hole's reason for an error, or the status's name."""
    try:
        return str(response.json()["error"]["message"])
    except (ValueError, KeyError, TypeError):
        return response.reason_phrase
