"""Copy a primary Pi-hole onto a secondary: `replicate` and `areplicate`.

Each call copies once. Afterwards, the secondary has the primary's groups,
lists, domain rules and clients, restored from a Teleporter backup, and its DNS,
resolver and database settings, copied key by key. A Teleporter restore of the
settings would copy the passwords and the web server's settings too, so the
secondary keeps its own of those, and of the settings that describe its machine,
such as the interface DNS listens on.
"""

import time
from collections.abc import Iterable
from typing import cast

import anyio
import httpx2
from clientx import raise_for_status
from pydantic import JsonValue

from gravitywell._client import AsyncPiHole, PiHole
from gravitywell.models import (
    ConfigSetting,
    ErrorResponse,
    GravityUpdate,
    ReplicationReport,
    RestoreParts,
    RestoreResponse,
)

# The settings topics a replica copies. The others stay the secondary's own:
# `webserver` (its passwords, port and TLS), `dhcp`, `ntp`, `files`, `misc`
# and `debug`, and any topic a newer FTL adds, until it's added here.
_TOPICS = ("dns", "resolver", "database")
# The settings in those topics that describe the secondary's own machine.
_OWN = ("dns.interface", "dns.listeningMode", "dns.port", "dns.reply", "dns.hostRecord")
# The gravity tables only: the settings are copied key by key instead.
_PARTS = RestoreParts(config=False, dhcp_leases=False)
# FTL restarts about 2 seconds after it answers a restore, and is down for
# about 2 more: how long to wait for it, and how often to check, in seconds.
_RESTART_TIMEOUT = 60.0
_POLL_INTERVAL = 0.5
_NO_RESTART = "The secondary didn't restart within {timeout:.0f} seconds of the restore."


def _is_own(key: str) -> bool:
    return any(key == own or key.startswith(f"{own}.") for own in _OWN)


def _changes(
    primary: Iterable[ConfigSetting], secondary: Iterable[ConfigSetting]
) -> tuple[dict[str, JsonValue], list[str]]:
    """Find the settings to change on the secondary, and those to leave.

    A setting an environment variable sets on the secondary can't be changed
    through the API: FTL refuses the whole change for one of them. So can't
    one the secondary's FTL doesn't have, which FTL would skip silently.
    """
    theirs = {setting.key: setting for setting in secondary}
    changes: dict[str, JsonValue] = {}
    skipped: list[str] = []
    for setting in primary:
        current = theirs.get(setting.key)
        if _is_own(setting.key) or (current is not None and current.value == setting.value):
            continue
        if current is None or current.set_by_environment:
            skipped.append(setting.key)
        else:
            changes[setting.key] = setting.value
    return changes, skipped


def _body(changes: dict[str, JsonValue]) -> dict[str, object]:
    """Nest dotted keys as a `PATCH /api/config` takes them."""
    config: dict[str, object] = {}
    for key, value in changes.items():
        *groups, name = key.split(".")
        node = config
        for group in groups:
            node = cast("dict[str, object]", node.setdefault(group, {}))
        node[name] = value
    return {"config": config}


def _report(
    restored: RestoreResponse, changes: dict[str, JsonValue], skipped: list[str], gravity: GravityUpdate | None
) -> ReplicationReport:
    return ReplicationReport(tables=restored.files, changed=list(changes), skipped=skipped, gravity=gravity)


def _wait_for_restart(api: PiHole, uptime: float) -> None:
    """Wait for FTL to restart after a restore.

    It restarts once its uptime, in milliseconds, is below what it was before
    the restore. Until then, it may still answer, or refuse connections.
    """
    deadline = time.monotonic() + _RESTART_TIMEOUT
    while True:
        try:
            if api.info.ftl().ftl.uptime < uptime:
                return
        except httpx2.TransportError:
            pass
        if time.monotonic() > deadline:
            raise TimeoutError(_NO_RESTART.format(timeout=_RESTART_TIMEOUT))
        time.sleep(_POLL_INTERVAL)


async def _await_restart(api: AsyncPiHole, uptime: float) -> None:
    deadline = time.monotonic() + _RESTART_TIMEOUT
    while True:
        try:
            if (await api.info.ftl()).ftl.uptime < uptime:
                return
        except httpx2.TransportError:
            pass
        if time.monotonic() > deadline:
            raise TimeoutError(_NO_RESTART.format(timeout=_RESTART_TIMEOUT))
        await anyio.sleep(_POLL_INTERVAL)


def _settings(api: PiHole) -> list[ConfigSetting]:
    return [setting for topic in _TOPICS for setting in api.config.settings(topic).settings]


async def _asettings(api: AsyncPiHole) -> list[ConfigSetting]:
    return [setting for topic in _TOPICS for setting in (await api.config.settings(topic)).settings]


def replicate(primary: PiHole, secondary: PiHole, *, update_gravity: bool = True) -> ReplicationReport:
    """Copy the primary Pi-hole's rules, lists and settings to the secondary.

    It copies them once, as they are when it runs: the secondary doesn't follow
    later changes, so call it again after them. It restores the primary's
    groups, lists, domain rules and clients onto the secondary, replacing its
    own, from a Teleporter backup that never leaves memory. It updates the
    secondary's gravity, so the lists' domains take effect, then copies the
    primary's `dns`, `resolver` and `database` settings, such as local DNS
    records and upstreams, in one change. The secondary keeps its passwords, web
    server, DHCP and NTP settings, the settings of its own machine
    (`dns.interface`, `dns.listeningMode`, `dns.port`, `dns.reply` and
    `dns.hostRecord`), and those an environment variable sets on it.

    It never changes the primary, and reads both Pi-holes before it changes
    the secondary, so a failed read leaves the secondary as it was. The
    restore restarts the secondary's FTL, which it waits for, and a settings
    change may restart it again: each pauses its DNS for a few seconds. With
    application passwords, both Pi-holes need `webserver.api.app_sudo` on: the
    backup and the restore answer 403 without it.

    Args:
        primary: The Pi-hole to copy from. It's only read.
        secondary: The Pi-hole to copy to.
        update_gravity: Whether to update the secondary's gravity after
            restoring the lists, which takes seconds to minutes. Without it, a
            list the secondary didn't have blocks nothing until its next
            update.

    Returns:
        The tables restored, the settings changed and skipped, and the gravity
        update.

    Raises:
        clientx.StatusError: If a Pi-hole answers with an error, its `body`
            an `ErrorResponse`. A failure after the restore leaves the
            secondary's gravity tables replaced.
        TimeoutError: If the secondary doesn't restart within a minute of
            the restore.
    """
    archive = b"".join(primary.teleporter.export())
    changes, skipped = _changes(_settings(primary), _settings(secondary))
    uptime = secondary.info.ftl().ftl.uptime
    restored = secondary.teleporter.restore(archive, _PARTS)
    _wait_for_restart(secondary, uptime)
    gravity = secondary.action.update_gravity() if update_gravity else None
    # Last, as a change that restarts FTL would interrupt the gravity update.
    if changes:
        raise_for_status(secondary.request("PATCH", "config", json=_body(changes)), error_model=ErrorResponse)
    return _report(restored, changes, skipped, gravity)


async def areplicate(primary: AsyncPiHole, secondary: AsyncPiHole, *, update_gravity: bool = True) -> ReplicationReport:
    """Copy the primary Pi-hole's rules, lists and settings: `replicate`, async.

    Args:
        primary: The Pi-hole to copy from. It's only read.
        secondary: The Pi-hole to copy to.
        update_gravity: Whether to update the secondary's gravity after
            restoring the lists, which takes seconds to minutes.

    Returns:
        The tables restored, the settings changed and skipped, and the gravity
        update.

    Raises:
        clientx.StatusError: If a Pi-hole answers with an error, its `body`
            an `ErrorResponse`. A failure after the restore leaves the
            secondary's gravity tables replaced.
        TimeoutError: If the secondary doesn't restart within a minute of
            the restore.
    """
    archive = b"".join([chunk async for chunk in await primary.teleporter.export()])
    changes, skipped = _changes(await _asettings(primary), await _asettings(secondary))
    uptime = (await secondary.info.ftl()).ftl.uptime
    restored = await secondary.teleporter.restore(archive, _PARTS)
    await _await_restart(secondary, uptime)
    gravity = await secondary.action.update_gravity() if update_gravity else None
    if changes:
        raise_for_status(await secondary.request("PATCH", "config", json=_body(changes)), error_model=ErrorResponse)
    return _report(restored, changes, skipped, gravity)
