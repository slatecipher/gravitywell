from collections.abc import Callable, Mapping
from pathlib import Path

import httpx2
import pytest

# What `serve`'s transport answers PiHoleAuth's logins and logouts with.
SESSION_BODY = {"session": {"sid": "sid-1"}, "took": 0.003}


@pytest.fixture
def anyio_backend() -> str:
    # Run async tests on asyncio only. anyio 4.10, the lowest version
    # `pyproject.toml` allows, runs them on trio too by default, even though
    # trio isn't installed.
    return "asyncio"


@pytest.fixture
def sent() -> list[httpx2.Request]:
    """The requests `serve`'s transport got, other than logins and logouts."""
    return []


@pytest.fixture
def serve(sent: list[httpx2.Request]) -> Callable[[object], httpx2.MockTransport]:
    """Make transports that answer like a Pi-hole.

    `serve(body)` answers each login and logout, and every other request with
    `body` as JSON, or `body` itself if it's an `httpx2.Response`, and records
    the request in `sent`. Test modules can't import from here, so each one
    names the type: `type Serve = Callable[[object], MockTransport]`.
    """

    def transport(body: object) -> httpx2.MockTransport:
        def handler(request: httpx2.Request) -> httpx2.Response:
            if request.url.path == "/api/auth":
                return httpx2.Response(200, json=SESSION_BODY)
            sent.append(request)
            if isinstance(body, httpx2.Response):
                return body
            return httpx2.Response(200, json=body)

        return httpx2.MockTransport(handler)

    return transport


@pytest.fixture
def route(sent: list[httpx2.Request]) -> Callable[[Mapping[str, object]], httpx2.MockTransport]:
    """Make transports that answer each request by its path.

    `route({"/api/dns/blocking": body, ...})` answers each login and logout,
    and every other request with the JSON body for its path, and records the
    request in `sent`. A path it has no body for fails the test. Test modules
    name the type: `type Route = Callable[[Mapping[str, object]],
    MockTransport]`.
    """

    def transport(bodies: Mapping[str, object]) -> httpx2.MockTransport:
        def handler(request: httpx2.Request) -> httpx2.Response:
            if request.url.path == "/api/auth":
                return httpx2.Response(200, json=SESSION_BODY)
            sent.append(request)
            return httpx2.Response(200, json=bodies[request.url.path])

        return httpx2.MockTransport(handler)

    return transport


@pytest.fixture
def config_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The folder saved Pi-holes are read from, in place of the real one.

    It points `XDG_CONFIG_HOME` at a temporary folder, so a test never reads
    the real saved Pi-holes.
    """
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    directory = tmp_path / "config" / "gravitywell"
    directory.mkdir(parents=True)
    return directory


@pytest.fixture
def save_config(config_dir: Path) -> Callable[..., None]:
    """Save Pi-holes in `config_dir`.

    `save_config(config, primary="password")` writes `config` as `config.toml`,
    and each keyword's password in its `.env` file. Test modules name the type:
    `type SaveConfig = Callable[..., None]`.
    """

    def save(config: str, **passwords: str) -> None:
        (config_dir / "config.toml").write_text(config, encoding="utf-8")
        for name, password in passwords.items():
            (config_dir / f"{name}.env").write_text(f"PIHOLE_PASSWORD='{password}'\n", encoding="utf-8")

    return save
