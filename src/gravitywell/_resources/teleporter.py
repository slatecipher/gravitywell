"""The Teleporter endpoints, under `/teleporter`: backups, for Python only.

A backup holds the password hashes, and a restore overwrites everything, so
neither is an AI tool: both are plain methods over private endpoints.
"""

from collections.abc import AsyncIterator, Iterator
from typing import Annotated

from clientx import ArgumentError, AsyncResource, File, Form, Json, Resource, Send, method

from gravitywell.models import RestoreParts, RestoreResponse

_GZIP_MAGIC = b"\x1f\x8b"


def _archive_file(archive: bytes) -> tuple[str, bytes, str]:
    """Name the upload by its type, as FTL accepts only `.zip` and `.tar.gz`.

    FTL finds an encrypted archive by its content, whatever its name.
    """
    if archive.startswith(_GZIP_MAGIC):
        return ("teleporter.tar.gz", archive, "application/gzip")
    return ("teleporter.zip", archive, "application/zip")


def _check_password(password: str | None) -> None:
    """Raise `ArgumentError` if the password is empty.

    An unset variable would otherwise make a plain backup, which its owner
    takes for an encrypted one.
    """
    if password == "":
        raise ArgumentError(
            "The backup's password is empty. Leave it out for a backup without one.", parameter="password"
        )


class Teleporter(Resource, prefix="/teleporter", tags=["teleporter"]):
    """Teleporter backups of the Pi-hole, for Python only."""

    # The raw requests for `export` below, which chooses between them. ClientX
    # leaves private names out of AI tools.
    @method.get("")
    def _export(self) -> Iterator[bytes]: ...

    @method.post("/export")
    def _export_encrypted(self, password: Annotated[str, Json()]) -> Iterator[bytes]: ...

    def export(self, *, password: str | None = None) -> Iterator[bytes]:
        """Download a Teleporter backup of the Pi-hole, encrypted if asked.

        It holds the settings (`pihole.toml`, with local DNS records, password
        hashes and the TOTP secret), the gravity database's groups, lists,
        domain rules and clients, the DHCP leases, the hosts file, and the
        network devices and diagnosis messages. With `password`, the Pi-hole
        encrypts it, and it can't be restored without that password. Without
        one, it's a plain zip archive: keep it as safe as a password.
        It's a stream: write each chunk to a file as it comes, with
        `async for chunk in await ...` in the async client. Not an AI tool, as
        it holds the password hashes.
        With an application password, it answers with an error (403) unless
        the Pi-hole's `webserver.api.app_sudo` setting is on.

        Args:
            password: A password to encrypt the backup with, up to 1024 bytes.
                An empty one raises `ArgumentError`.

        Returns:
            The archive, in chunks.
        """
        _check_password(password)
        if password is None:
            return self._export()
        return self._export_encrypted(password)

    # The raw request for `restore` below, which names the file as FTL needs.
    @method.post("")
    def _restore(
        self,
        file: Annotated[tuple[str, bytes, str], File()],
        parts: Annotated[RestoreParts, Form(alias="import"), Send(json_part=True)],
        password: Annotated[str | None, Form()] = None,
    ) -> RestoreResponse: ...

    def restore(
        self, archive: bytes, parts: RestoreParts | None = None, *, password: str | None = None
    ) -> RestoreResponse:
        """Restore the Pi-hole from a Teleporter backup, replacing its contents.

        Each part restored overwrites the current one: the settings, the DHCP
        leases, and each gravity table, such as the domain rules. FTL restarts
        afterwards, so DNS and the API pause for a few seconds. It takes the
        archives `export` makes, and Pi-hole v5's `.tar.gz` ones. Not an AI
        tool.
        A wrong or missing password, or one for an archive without one, answers
        with an error (400) and restores nothing.
        With an application password, it answers with an error (403) unless
        the Pi-hole's `webserver.api.app_sudo` setting is on.

        Args:
            archive: The archive's bytes, such as a file `export` wrote.
            parts: What to restore. Everything by default.
            password: The password the backup was encrypted with. An empty one
                raises `ArgumentError`.

        Returns:
            The files and gravity tables restored.
        """
        _check_password(password)
        return self._restore(_archive_file(archive), parts or RestoreParts(), password)


class AsyncTeleporter(AsyncResource, prefix="/teleporter", tags=["teleporter"]):
    """Teleporter backups of the Pi-hole, for Python only."""

    # The raw requests for `export` below, which chooses between them. ClientX
    # leaves private names out of AI tools.
    @method.get("")
    async def _export(self) -> AsyncIterator[bytes]: ...

    @method.post("/export")
    async def _export_encrypted(self, password: Annotated[str, Json()]) -> AsyncIterator[bytes]: ...

    async def export(self, *, password: str | None = None) -> AsyncIterator[bytes]:
        """Download a Teleporter backup of the Pi-hole, encrypted if asked.

        It holds the settings (`pihole.toml`, with local DNS records, password
        hashes and the TOTP secret), the gravity database's groups, lists,
        domain rules and clients, the DHCP leases, the hosts file, and the
        network devices and diagnosis messages. With `password`, the Pi-hole
        encrypts it, and it can't be restored without that password. Without
        one, it's a plain zip archive: keep it as safe as a password.
        It's a stream: write each chunk to a file as it comes, with
        `async for chunk in await ...` in the async client. Not an AI tool, as
        it holds the password hashes.
        With an application password, it answers with an error (403) unless
        the Pi-hole's `webserver.api.app_sudo` setting is on.

        Args:
            password: A password to encrypt the backup with, up to 1024 bytes.
                An empty one raises `ArgumentError`.

        Returns:
            The archive, in chunks.
        """
        _check_password(password)
        if password is None:
            return await self._export()
        return await self._export_encrypted(password)

    # The raw request for `restore` below, which names the file as FTL needs.
    @method.post("")
    async def _restore(
        self,
        file: Annotated[tuple[str, bytes, str], File()],
        parts: Annotated[RestoreParts, Form(alias="import"), Send(json_part=True)],
        password: Annotated[str | None, Form()] = None,
    ) -> RestoreResponse: ...

    async def restore(
        self, archive: bytes, parts: RestoreParts | None = None, *, password: str | None = None
    ) -> RestoreResponse:
        """Restore the Pi-hole from a Teleporter backup, replacing its contents.

        Each part restored overwrites the current one: the settings, the DHCP
        leases, and each gravity table, such as the domain rules. FTL restarts
        afterwards, so DNS and the API pause for a few seconds. It takes the
        archives `export` makes, and Pi-hole v5's `.tar.gz` ones. Not an AI
        tool.
        A wrong or missing password, or one for an archive without one, answers
        with an error (400) and restores nothing.
        With an application password, it answers with an error (403) unless
        the Pi-hole's `webserver.api.app_sudo` setting is on.

        Args:
            archive: The archive's bytes, such as a file `export` wrote.
            parts: What to restore. Everything by default.
            password: The password the backup was encrypted with. An empty one
                raises `ArgumentError`.

        Returns:
            The files and gravity tables restored.
        """
        _check_password(password)
        return await self._restore(_archive_file(archive), parts or RestoreParts(), password)
