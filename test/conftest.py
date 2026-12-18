import json
import re
import socket
import ssl
import threading
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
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


@pytest.fixture(autouse=True, scope="session")
def _away_from_the_real_config(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    """Point `XDG_CONFIG_HOME` at an empty folder, for every test.

    `GRAVITYWELL_CONFIG_DIR`, which would win over it, is unset.

    A test that reads saved Pi-holes without `config_dir` then finds none,
    rather than the real ones and their passwords. It's set for the session,
    so a test's `monkeypatch.undo()` restores this folder, not the real one.
    """
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("XDG_CONFIG_HOME", str(tmp_path_factory.mktemp("no-saved-pi-holes")))
        patch.delenv("GRAVITYWELL_CONFIG_DIR", raising=False)
        yield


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
def write_config(config_dir: Path) -> Callable[..., None]:
    """Write saved Pi-holes' files in `config_dir` by hand.

    `write_config(config, primary="password")` writes `config` as `config.toml`,
    and each keyword's password in its section of `credentials.toml`, which it
    leaves out without one. Test modules name the type:
    `type WriteConfig = Callable[..., None]`.
    """

    def write(config: str, **passwords: str) -> None:
        (config_dir / "config.toml").write_text(config, encoding="utf-8")
        if passwords:
            sections = "".join(f"[{name}]\npassword = {json.dumps(password)}\n" for name, password in passwords.items())
            (config_dir / "credentials.toml").write_text(sections, encoding="utf-8")

    return write


DATA = Path(__file__).resolve().parent / "data"
# What `tls_server` answers a login, a logout and every other request with.
TLS_BODIES = {"/api/auth": SESSION_BODY, "*": {"blocking": "enabled", "timer": None, "took": 0.0001}}
_RESPONSE = b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: %d\r\nConnection: close\r\n\r\n%s"


@dataclass
class TLSServer:
    """A TLS server's port, and the bytes each connection sent it."""

    port: int
    received: list[bytes] = field(default_factory=list[bytes])
    done: threading.Condition = field(default_factory=threading.Condition)

    def record(self, data: bytes) -> None:
        with self.done:
            self.received.append(data)
            self.done.notify_all()

    def connections(self, count: int = 1) -> list[bytes]:
        """Wait for `count` connections to end, and return what each sent."""
        with self.done:
            assert self.done.wait_for(lambda: len(self.received) >= count, timeout=5)
            return list(self.received)


def _answer(request: bytes) -> bytes:
    path = request.split(b" ", 2)[1].decode() if request.count(b" ") >= 2 else ""
    body = json.dumps(TLS_BODIES.get(path, TLS_BODIES["*"])).encode()
    return _RESPONSE % (len(body), body)


def _complete(request: bytes) -> bool:
    """Say whether a request has arrived whole, its body included.

    Closing the socket on a body not yet read would send a reset, which can
    reach the client before the response, as a `ReadError`.
    """
    head, separator, body = request.partition(b"\r\n\r\n")
    if not separator:
        return False
    length = re.search(rb"(?im)^content-length:\s*(\d+)", head)
    return len(body) >= (int(length[1]) if length else 0)


def _serve_tls(listener: socket.socket, context: ssl.SSLContext, server: TLSServer, stop: threading.Event) -> None:
    while not stop.is_set():
        try:
            raw, _ = listener.accept()
        except TimeoutError:
            continue
        except OSError:
            return
        with raw:
            raw.settimeout(5)
            try:
                tls = context.wrap_socket(raw, server_side=True)
            except (ssl.SSLError, OSError):
                server.record(b"")
                continue
            data = b""
            try:
                while not _complete(data):
                    chunk = tls.recv(65536)
                    if not chunk:
                        break
                    data += chunk
                if data:
                    tls.sendall(_answer(data))
            except (ssl.SSLError, OSError):
                pass
            server.record(data)
            try:
                tls.close()
            except OSError:
                pass


@pytest.fixture
def tls_server() -> Iterator[Callable[[str, str], TLSServer]]:
    """Start TLS servers on 127.0.0.1: `tls_server("pihole.pem", "pihole.key")`.

    Each answers a Pi-hole's login and logout, and every other request with a
    blocking status, one request per connection, and records what each
    connection sent, so a refused one can be shown to have sent nothing. It's
    on the loopback interface: the tests still never reach the network. Test
    modules name the type: `type StartServer = Callable[[str, str], Any]`.
    """
    stops: list[tuple[threading.Event, threading.Thread, socket.socket]] = []

    def start(certificate: str, key: str) -> TLSServer:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(DATA / certificate, DATA / key)
        listener = socket.create_server(("127.0.0.1", 0))
        listener.settimeout(0.1)
        server = TLSServer(listener.getsockname()[1])
        stop = threading.Event()
        thread = threading.Thread(target=_serve_tls, args=(listener, context, server, stop), daemon=True)
        thread.start()
        stops.append((stop, thread, listener))
        return server

    yield start
    for stop, thread, listener in stops:
        stop.set()
        thread.join(5)
        listener.close()
