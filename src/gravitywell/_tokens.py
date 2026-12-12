"""Tokens for `gravitywell mcp --http`: making, loading and saving them."""

import hashlib
import re
import secrets
import tomllib
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, cast, get_args

from gravitywell._config import default_dir, toml_string, write_private

type AccessLevel = Literal["read", "write", "destructive"]

ACCESS_LEVELS: tuple[AccessLevel, ...] = get_args(AccessLevel.__value__)
TOKENS_FILE = "tokens.toml"
# A table name TOML takes bare, short enough for a log line.
_NAME = re.compile(r"[A-Za-z0-9_-]{1,64}")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_KEYS = {"sha256", "access", "areas"}
# Marks a gravitywell token, as in a secret scanner's rules. Not a password.
_PREFIX = "gw_"  # noqa: S105
_HEADER = (
    "# The tokens `gravitywell mcp --http` accepts, by name: each one's SHA-256 hash,\n"
    "# never the token, its access level, and the areas it may use, if not all.\n"
)


@dataclass(frozen=True)
class TokenConfig:
    """A token for `gravitywell mcp --http`: whose it is, and what it may do.

    Attributes:
        name: Whose token it is, such as `alice`: up to 64 letters, digits,
            `-` and `_`. The server logs it with each tool call.
        sha256: The token's SHA-256 hash, in lowercase hex, left out of the
            `repr`. The token itself is never saved.
        access: What its tools may do, as `gravitywell.mcp.Access` takes it.
        areas: The API areas it may use, such as `("stats",)`, or `None` for
            every area.
    """

    name: str
    sha256: str = field(repr=False)
    access: AccessLevel
    areas: tuple[str, ...] | None = None


def load_tokens() -> list[TokenConfig]:
    """Load the saved tokens, in the order they're saved.

    It reads `tokens.toml`, in the folder `load_config()` reads. An empty list
    means the file exists and holds no token: a server given it refuses every
    request, rather than serving without tokens.

    Raises:
        FileNotFoundError: If `tokens.toml` is missing: no token was ever saved.
        ValueError: If it isn't valid TOML, or has a wrong name or value, or
            the same token twice.
    """
    tokens_file = default_dir() / TOKENS_FILE
    with tokens_file.open("rb") as file:
        try:
            saved = tomllib.load(file)
        except tomllib.TOMLDecodeError as error:
            raise ValueError(f"{tokens_file} isn't valid TOML: {error}") from error
    tokens = [_token(tokens_file, name, section) for name, section in saved.items()]
    seen: dict[str, str] = {}
    for token in tokens:
        if token.sha256 in seen:
            raise ValueError(f"[{token.name}] and [{seen[token.sha256]}] in {tokens_file} are the same token.")
        seen[token.sha256] = token.name
    return tokens


def _token(tokens_file: Path, name: str, section: object) -> TokenConfig:
    """Build one token from its section: `ValueError` for a wrong one."""
    if not is_valid_name(name):
        raise ValueError(f"[{name}] in {tokens_file} isn't a token's name: use up to 64 letters, digits, - and _.")
    if not isinstance(section, dict):
        raise ValueError(f"{name} in {tokens_file} must be a section, [{name}].")
    settings = cast("dict[str, object]", section)
    unknown = sorted(settings.keys() - _KEYS)
    if unknown:
        raise ValueError(f"[{name}] in {tokens_file} has unknown keys: {', '.join(unknown)}.")
    sha256 = settings.get("sha256")
    if not isinstance(sha256, str) or not _SHA256.fullmatch(sha256):
        raise ValueError(f"sha256 in [{name}] of {tokens_file} must be a SHA-256 hash: 64 lowercase hex digits.")
    access = settings.get("access")
    if access not in ACCESS_LEVELS:
        levels = ", ".join(ACCESS_LEVELS)
        raise ValueError(f"access in [{name}] of {tokens_file} must be one of {levels}.")
    areas = settings.get("areas")
    if areas is None:
        return TokenConfig(name, sha256, access)
    items = cast("list[object]", areas) if isinstance(areas, list) else []
    if not items or not all(isinstance(area, str) and area for area in items):
        raise ValueError(
            f'areas in [{name}] of {tokens_file} must be a list of areas, such as ["stats"]: leave it out for all.'
        )
    return TokenConfig(name, sha256, access, tuple(cast("list[str]", items)))


def save_tokens(tokens: Iterable[TokenConfig]) -> None:
    """Save the tokens, in place of any saved before.

    It writes `tokens.toml` as `load_tokens()` reads it, readable only by you
    and replaced in one step, creating the folder if need be. With no tokens,
    it still writes the file, so a server refuses every request rather than
    serving without tokens.
    """
    directory = default_dir()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    write_private(directory / TOKENS_FILE, _HEADER + "".join(_section(token) for token in tokens))


def _section(token: TokenConfig) -> str:
    lines = [f"\n[{token.name}]", f'sha256 = "{token.sha256}"', f'access = "{token.access}"']
    if token.areas is not None:
        lines.append(f"areas = [{', '.join(toml_string(area) for area in token.areas)}]")
    return "\n".join(lines) + "\n"


def is_valid_name(name: str) -> bool:
    return bool(_NAME.fullmatch(name))


def new_token() -> str:
    """Return a new random token: `gw_` and 256 random bits, in base64."""
    return _PREFIX + secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Return a token's SHA-256 hash, in lowercase hex.

    A fast hash is enough: a token is 256 random bits, which no one can guess
    from its hash, unlike a password.
    """
    return hashlib.sha256(token.encode()).hexdigest()
