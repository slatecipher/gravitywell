"""Turn Pi-hole errors into messages a person at the command line can act on.

Subcommands let the errors of their requests through, and `PiHoleGroup`, the
root command's class, says what went wrong, once, for all of them.
"""

from typing import Any

import click
from httpx2 import URL, HTTPStatusError, RequestError, Response

_APP_SUDO = "With an application password, the Pi-hole needs webserver.api.app_sudo on."


class PiHoleGroup(click.Group):
    """A group whose subcommands' Pi-hole errors become `ClickException`s."""

    def invoke(self, ctx: click.Context) -> Any:
        try:
            return super().invoke(ctx)
        except HTTPStatusError as error:
            status = error.response.status_code
            message = f"{site(error.request.url)} answered {status} ({reason(error.response)})."
            raise click.ClickException(f"{message} {_APP_SUDO}" if status == 403 else message) from error
        except RequestError as error:
            # Some errors, such as timeouts, have no message.
            why = str(error) or type(error).__name__
            raise click.ClickException(f"Couldn't reach {site(error.request.url)}: {why}.") from error
        except TimeoutError as error:
            raise click.ClickException(str(error) or "A Pi-hole took too long to answer.") from error


def reason(response: Response) -> str:
    """Return the Pi-hole's reason for an error, or the status's name."""
    try:
        return str(response.json()["error"]["message"])
    except (ValueError, KeyError, TypeError):
        return response.reason_phrase


def site(url: URL) -> URL:
    """Return the Pi-hole's URL without the request's path and query."""
    return url.copy_with(path="/", query=None)
