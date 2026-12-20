"""The log endpoints, under `/logs`.

FTL's logs can hold secrets. With `debug.api` on, FTL 6.9 and older log the
session ID of each request, the expected CSRF token of a failed request, and
the password hash and its salt at each login. Any release logs `sid = ...`
after a database error. The methods redact each (`_SECRETS`), so a log never
hands a model a session or a hash to guess the password from. When FTL
changes, check its new log lines for one.
"""

import re
from typing import Annotated, Literal

from clientx import AsyncResource, Query, Resource, method
from clientx.tools import tool
from pydantic import Field

from gravitywell.models import LogResponse

_LogName = Literal["dnsmasq", "ftl", "webserver"]
# Plain aliases, so AI tools' schemas inline them.
_NextId = Annotated[int | None, Field(ge=0)]
_Lines = Annotated[int | None, Field(ge=1)]

# The secrets in log lines, each after its first group, as FTL 6.9 logs them
# with the `debug.api` setting on.
_SECRETS = (
    # `Read sid="..."` for each request, and requests' query strings, where
    # some clients send `sid=...`; after a database error, `sid = ...`.
    re.compile(r'\b(sid\s*=\s*"?)[^\s"&;]+', re.IGNORECASE),
    # A failed request's CSRF token, and the one its session expects:
    # `API Authentication: FAIL (..., received "...", expected "...")`.
    re.compile(r'(\b(?:received|expected) ")[^"]*'),
    # The password hash at each login: `Parsed PHC string: '$BALLOON...'`,
    # then `   -> Salt: '...'` and `   -> Hash: '...'`.
    re.compile(r"((?:Parsed PHC string|-> Salt|-> Hash): ')[^']*"),
)


def _redact(message: str) -> str:
    for secret in _SECRETS:
        message = secret.sub(r"\1<redacted>", message)
    return message


def _clean(response: LogResponse, lines: int | None) -> LogResponse:
    """Keep the newest `lines` lines, with their secrets redacted."""
    kept = response.log if lines is None else response.log[max(len(response.log) - lines, 0) :]
    redacted = [line.model_copy(update={"message": _redact(line.message)}) for line in kept]
    return response.model_copy(update={"log": redacted})


class Logs(Resource, prefix="/logs", tags=["logs"]):
    """The logs of the Pi-hole's DNS resolver, FTL and web server."""

    # The raw request for the methods below, which keep the newest lines and
    # redact secrets. ClientX leaves private names out of AI tools.
    @method.get("/{name}")
    def _log(self, name: _LogName, next_id: Annotated[int | None, Query(alias="nextID")] = None) -> LogResponse: ...

    @tool(read_only=True, idempotent=True)
    def dnsmasq(self, next_id: _NextId = None, lines: _Lines = None) -> LogResponse:
        """Fetch the newest lines of the DNS resolver's log, dnsmasq's.

        It logs each query step by step: who asked, whether it was blocked,
        answered from the cache or forwarded, and the reply, along with DHCP
        and the resolver's own events. Use it to trace how one query was
        answered; to list queries or see which were blocked, the query log is
        easier to read. Pi-hole keeps the last 512 lines. It changes nothing.

        Args:
            next_id: `next_id` from an earlier call, to get only the lines
                written since, for polling: with nothing new, no lines. Leave
                it out to get every line kept, and again when a call returns
                a lower `next_id` than it was given: the log started over.
            lines: How many of the newest lines to return, at least 1. All of
                them by default.
        """
        return _clean(self._log("dnsmasq", next_id), lines)

    @tool(read_only=True, idempotent=True)
    def ftl(self, next_id: _NextId = None, lines: _Lines = None) -> LogResponse:
        """Fetch the newest lines of FTL's log, Pi-hole's own.

        It logs FTL's startup, gravity and database work, and its warnings and
        errors, each with a priority. Use it to find out why something failed;
        the diagnosis messages sum up the problems Pi-hole found. Pi-hole keeps
        the last 512 lines. Session IDs, CSRF tokens and password hashes,
        which FTL logs when its `debug.api` setting is on, read as
        `<redacted>`. It changes nothing.

        Args:
            next_id: `next_id` from an earlier call, to get only the lines
                written since, for polling: with nothing new, no lines. Leave
                it out to get every line kept, and again when a call returns
                a lower `next_id` than it was given: the log started over.
            lines: How many of the newest lines to return, at least 1. All of
                them by default.
        """
        return _clean(self._log("ftl", next_id), lines)

    @tool(read_only=True, idempotent=True)
    def webserver(self, next_id: _NextId = None, lines: _Lines = None) -> LogResponse:
        """Fetch the newest lines of the web server's log.

        It logs the web server's startup, TLS and errors, and each request it
        serves when FTL's `debug.api` setting is on. Use it when the web
        interface or the API doesn't answer as expected. Pi-hole keeps the last
        512 lines. Session IDs in requests read as `<redacted>`. It changes
        nothing.

        Args:
            next_id: `next_id` from an earlier call, to get only the lines
                written since, for polling: with nothing new, no lines. Leave
                it out to get every line kept, and again when a call returns
                a lower `next_id` than it was given: the log started over.
            lines: How many of the newest lines to return, at least 1. All of
                them by default.
        """
        return _clean(self._log("webserver", next_id), lines)


class AsyncLogs(AsyncResource, prefix="/logs", tags=["logs"]):
    """The logs of the Pi-hole's DNS resolver, FTL and web server."""

    # The raw request for the methods below, which keep the newest lines and
    # redact secrets. ClientX leaves private names out of AI tools.
    @method.get("/{name}")
    async def _log(
        self, name: _LogName, next_id: Annotated[int | None, Query(alias="nextID")] = None
    ) -> LogResponse: ...

    @tool(read_only=True, idempotent=True)
    async def dnsmasq(self, next_id: _NextId = None, lines: _Lines = None) -> LogResponse:
        """Fetch the newest lines of the DNS resolver's log, dnsmasq's.

        It logs each query step by step: who asked, whether it was blocked,
        answered from the cache or forwarded, and the reply, along with DHCP
        and the resolver's own events. Use it to trace how one query was
        answered; to list queries or see which were blocked, the query log is
        easier to read. Pi-hole keeps the last 512 lines. It changes nothing.

        Args:
            next_id: `next_id` from an earlier call, to get only the lines
                written since, for polling: with nothing new, no lines. Leave
                it out to get every line kept, and again when a call returns
                a lower `next_id` than it was given: the log started over.
            lines: How many of the newest lines to return, at least 1. All of
                them by default.
        """
        return _clean(await self._log("dnsmasq", next_id), lines)

    @tool(read_only=True, idempotent=True)
    async def ftl(self, next_id: _NextId = None, lines: _Lines = None) -> LogResponse:
        """Fetch the newest lines of FTL's log, Pi-hole's own.

        It logs FTL's startup, gravity and database work, and its warnings and
        errors, each with a priority. Use it to find out why something failed;
        the diagnosis messages sum up the problems Pi-hole found. Pi-hole keeps
        the last 512 lines. Session IDs, CSRF tokens and password hashes,
        which FTL logs when its `debug.api` setting is on, read as
        `<redacted>`. It changes nothing.

        Args:
            next_id: `next_id` from an earlier call, to get only the lines
                written since, for polling: with nothing new, no lines. Leave
                it out to get every line kept, and again when a call returns
                a lower `next_id` than it was given: the log started over.
            lines: How many of the newest lines to return, at least 1. All of
                them by default.
        """
        return _clean(await self._log("ftl", next_id), lines)

    @tool(read_only=True, idempotent=True)
    async def webserver(self, next_id: _NextId = None, lines: _Lines = None) -> LogResponse:
        """Fetch the newest lines of the web server's log.

        It logs the web server's startup, TLS and errors, and each request it
        serves when FTL's `debug.api` setting is on. Use it when the web
        interface or the API doesn't answer as expected. Pi-hole keeps the last
        512 lines. Session IDs in requests read as `<redacted>`. It changes
        nothing.

        Args:
            next_id: `next_id` from an earlier call, to get only the lines
                written since, for polling: with nothing new, no lines. Leave
                it out to get every line kept, and again when a call returns
                a lower `next_id` than it was given: the log started over.
            lines: How many of the newest lines to return, at least 1. All of
                them by default.
        """
        return _clean(await self._log("webserver", next_id), lines)
