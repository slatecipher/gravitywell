"""The `gravitywell-mcp` command: `gravitywell mcp`, set up by the environment.

An MCP client's settings hold a command and environment variables, so this runs
the server from those alone:

    PIHOLE_URL=http://pi.hole PIHOLE_PASSWORD=... gravitywell-mcp

The same variables with `PIHOLE_SECONDARY_` name a second Pi-hole. Without any,
it serves the Pi-holes that `gravitywell setup` saved. `GRAVITYWELL_ACCESS` sets
`--access`, and the command's arguments go to `gravitywell mcp`.

The Claude Desktop bundle runs this same file, so it's one module that imports
only gravitywell.
"""

import os
import sys
from collections.abc import Mapping, Sequence

from gravitywell._cli import cli

_URLS = ("PIHOLE_URL", "PIHOLE_SECONDARY_URL")
_PASSWORDS = ("PIHOLE_PASSWORD", "PIHOLE_SECONDARY_PASSWORD")
_SETTINGS = (
    *_URLS,
    *_PASSWORDS,
    "PIHOLE_KEY_PIN",
    "PIHOLE_SECONDARY_KEY_PIN",
    "PIHOLE_VERIFY",
    "PIHOLE_SECONDARY_VERIFY",
    "GRAVITYWELL_ACCESS",
)


def settings(environ: Mapping[str, str]) -> dict[str, str]:
    """Return the settings given, with the URLs tidied.

    A client's form can send a field left empty as an empty value, or as its
    own unfilled `${user_config.name}`, so both count as not set. But an empty
    password is kept, as gravitywell does, for a Pi-hole without one. A URL may
    be what a browser shows, such as `pi.hole/admin/`.
    """
    given = {name: environ[name] for name in _SETTINGS if name in environ}
    given = {
        name: value
        for name, value in given.items()
        if (value.strip() or name in _PASSWORDS) and not value.startswith("${user_config.")
    }
    for name in given.keys() & set(_URLS):
        url = given[name].strip()
        url = url if "://" in url else f"http://{url}"
        given[name] = url.rstrip("/").removesuffix("/admin")
    return given


def arguments(given: Mapping[str, str], extra: Sequence[str]) -> list[str]:
    """Return `gravitywell`'s arguments; `extra` wins over the environment."""
    from_env = any(given.get(name) for name in (*_URLS, *_PASSWORDS))
    access = given.get("GRAVITYWELL_ACCESS", "").strip().lower()
    return [*(["--env"] if from_env else []), "mcp", *(["--access", access] if access else []), *extra]


def main() -> None:
    """Run the MCP server."""
    given = settings(os.environ)
    for name in _SETTINGS:
        os.environ.pop(name, None)
    os.environ.update(given)
    cli.main(args=arguments(given, sys.argv[1:]), prog_name="gravitywell")


if __name__ == "__main__":
    main()
