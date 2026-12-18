import json
import runpy
import shutil
import ssl
import subprocess  # noqa: S404 - checks imports in a fresh interpreter
import sys
from collections.abc import Callable
from importlib.metadata import entry_points
from pathlib import Path
from typing import Any

import httpx2
import pytest
from click.testing import CliRunner, Result

from gravitywell import PiHole
from gravitywell._cli import cli
from gravitywell.config import PiHoleConfig, load_config
from gravitywell.models import GravityUpdate, ReplicationReport
from gravitywell.tls import key_pin

CA_FILE = Path(__file__).parent / "data" / "ca.pem"
# The Pi-hole's own certificate, shaped like FTL's: see test_tls.py.
PIHOLE_PEM = (Path(__file__).parent / "data" / "pihole.pem").read_text()
PIHOLE_DER = ssl.PEM_cert_to_DER_cert(PIHOLE_PEM.split("-----END CERTIFICATE-----")[0] + "-----END CERTIFICATE-----")
PASSWORD = "app-password"
SESSION_BODY = {"session": {"sid": "sid-1"}, "took": 0}
VERSION_BODY = {
    "version": {
        name: {"local": {"version": version}} for name, version in [("core", "v6.6"), ("web", "v6"), ("ftl", "v6")]
    },
    "took": 0,
}
REFUSED = httpx2.Response(401, json={"error": {"key": "unauthorized", "message": "Unauthorized"}, "took": 0})
PRIMARY = '[primary]\nurl = "http://primary.lan"\nverify = true\n'
SECONDARY = '[secondary]\nurl = "http://secondary.lan"\nverify = true\n'
type Handler = Callable[[httpx2.Request], httpx2.Response]
# conftest.py's `write_config` fixture.
type WriteConfig = Callable[..., None]

# Setup saves in a temporary folder, never in the real one.
pytestmark = pytest.mark.usefixtures("config_dir")


def pi_hole_v6(request: httpx2.Request) -> httpx2.Response:
    """Answer the login, logout and version request as a Pi-hole v6 does."""
    if request.url.path == "/api/auth":
        return httpx2.Response(200, json=SESSION_BODY)
    if request.url.path == "/api/info/version":
        return httpx2.Response(200, json=VERSION_BODY)
    return httpx2.Response(404)


def failing(path: str, response: httpx2.Response) -> Handler:
    """Answer as a Pi-hole v6 does, but `path` with `response`."""

    def handler(request: httpx2.Request) -> httpx2.Response:
        return response if request.url.path == path else pi_hole_v6(request)

    return handler


def unreachable(request: httpx2.Request) -> httpx2.Response:
    raise httpx2.ConnectError("Connection refused", request=request)


@pytest.fixture
def certificates(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, int]]:
    """Fetch no certificate: setup says it couldn't, and asks how to check.

    It records the host and port of each fetch. A test that offers a
    certificate patches `fetch_certificate` itself.
    """
    fetched: list[tuple[str, int]] = []

    def fetch(host: str, port: int) -> bytes:
        fetched.append((host, port))
        raise ConnectionRefusedError(111, "Connection refused")

    monkeypatch.setattr("gravitywell._cli.trust.fetch_certificate", fetch)
    return fetched


@pytest.fixture
def reach(monkeypatch: pytest.MonkeyPatch, certificates: list[tuple[str, int]]) -> Callable[[Handler], None]:
    """Send setup's requests to a handler, rather than the network."""

    def use(handler: Handler) -> None:
        def pi_hole(url: str, **kwargs: Any) -> PiHole:
            return PiHole(url, transport=httpx2.MockTransport(handler), **kwargs)

        monkeypatch.setattr("gravitywell._cli.setup.PiHole", pi_hole)

    return use


def setup(*answers: str) -> Result:
    return CliRunner().invoke(cli, ["setup"], input="".join(f"{answer}\n" for answer in answers))


@pytest.mark.parametrize("password", [PASSWORD, ""], ids=["password", "no password"])
def test_setup_saves_a_primary_pi_hole_that_logs_in(
    password: str, config_dir: Path, reach: Callable[[Handler], None]
) -> None:
    reach(pi_hole_v6)

    result = setup("http://pi.hole", password, "n")

    assert result.exit_code == 0, result.output
    assert "Logged in to Pi-hole v6.6 at http://pi.hole." in result.output
    assert f"Saved config.toml and credentials.toml in {config_dir}." in result.output
    assert load_config().primary == PiHoleConfig("http://pi.hole", password, True)


def test_setup_saves_a_secondary(config_dir: Path, reach: Callable[[Handler], None]) -> None:
    reach(pi_hole_v6)

    result = setup("http://primary.lan", PASSWORD, "y", "https://pi.hole", "false", "secondary-password")

    assert result.exit_code == 0, result.output
    assert f"Saved config.toml and credentials.toml in {config_dir}." in result.output
    assert load_config().secondary == PiHoleConfig("https://pi.hole", "secondary-password", False)


def test_setup_checks_an_https_certificate_by_default(reach: Callable[[Handler], None]) -> None:
    reach(pi_hole_v6)

    # An empty answer takes the default.
    result = setup("https://pi.hole", "", PASSWORD, "n")

    assert result.exit_code == 0, result.output
    assert load_config().primary.verify is True


def test_setup_never_shows_the_password(reach: Callable[[Handler], None]) -> None:
    reach(pi_hole_v6)

    result = setup("http://pi.hole", PASSWORD, "n")

    assert (result.exit_code, PASSWORD in result.output) == (0, False)


def test_setup_asks_again_for_a_url_that_isnt_one(reach: Callable[[Handler], None]) -> None:
    reach(pi_hole_v6)

    result = setup("pi.hole", "http://pi.hole", PASSWORD, "n")

    assert "Give an http:// or https:// URL, such as http://pi.hole." in result.output
    assert load_config().primary.url == "http://pi.hole"


def test_setup_saves_a_ca_file_as_an_absolute_path(
    config_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reach: Callable[[Handler], None]
) -> None:
    reach(pi_hole_v6)
    monkeypatch.chdir(tmp_path)
    shutil.copy(CA_FILE, tmp_path / "ca.pem")

    result = setup("https://pi.hole", "ca.pem", PASSWORD, "n")

    assert result.exit_code == 0, result.output
    assert f'verify = "{(tmp_path / "ca.pem").resolve()}"' in (config_dir / "config.toml").read_text()
    assert isinstance(load_config().primary.verify, ssl.SSLContext)


@pytest.mark.parametrize(
    ("answer", "message"),
    [("missing.pem", "Can't read "), ("not-a-ca.pem", "Can't load the CA file ")],
    ids=["missing", "not a certificate"],
)
def test_setup_asks_again_for_a_ca_file_it_cant_load(
    answer: str, message: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reach: Callable[[Handler], None]
) -> None:
    reach(pi_hole_v6)
    monkeypatch.chdir(tmp_path)
    (tmp_path / "not-a-ca.pem").write_text("Not a certificate.\n")

    result = setup("https://pi.hole", answer, "false", PASSWORD, "n")

    assert f"Error: {message}{(tmp_path / answer).resolve()}" in result.output
    assert load_config().primary.verify is False


@pytest.mark.parametrize(
    ("handler", "problem"),
    [
        pytest.param(failing("/api/auth", REFUSED), "The Pi-hole refused the password.", id="refused"),
        pytest.param(
            failing(
                "/api/info/version",
                httpx2.Response(
                    500,
                    json={"error": {"key": "database_error", "message": "Database locked", "hint": None}, "took": 0},
                ),
            ),
            "http://pi.hole answered 500 (Database locked). Is it a Pi-hole v6?",
            id="Pi-hole error",
        ),
        pytest.param(
            failing("/api/auth", httpx2.Response(404, text="Not found")),
            "http://pi.hole answered 404 (Not Found). Is it a Pi-hole v6?",
            id="not a Pi-hole",
        ),
        pytest.param(unreachable, "Couldn't reach http://pi.hole: Connection refused.", id="unreachable"),
        pytest.param(
            failing("/api/info/version", httpx2.Response(200, json={"version": "5"})),
            "http://pi.hole doesn't answer as a Pi-hole v6 does.",
            id="not v6",
        ),
    ],
)
def test_setup_says_what_went_wrong_and_saves_anyway_if_asked(
    handler: Handler, problem: str, reach: Callable[[Handler], None]
) -> None:
    reach(handler)

    result = setup("http://pi.hole", PASSWORD, "y", "n")

    assert result.exit_code == 0, result.output
    assert f"{problem} Save it anyway?" in result.output
    assert load_config().primary == PiHoleConfig("http://pi.hole", PASSWORD, True)


def test_setup_asks_again_when_you_dont_save_a_pi_hole_that_failed(reach: Callable[[Handler], None]) -> None:
    logins: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.method == "POST" and request.url.path == "/api/auth":
            logins.append(json.loads(request.content)["password"])
            if len(logins) == 1:
                return REFUSED
        return pi_hole_v6(request)

    reach(handler)

    # The second time, an empty answer keeps the URL given the first time.
    result = setup("http://pi.hole", "wrong-password", "n", "", PASSWORD, "n")

    assert result.exit_code == 0, result.output
    assert "URL, such as http://pi.hole [http://pi.hole]:" in result.output
    assert logins == ["wrong-password", PASSWORD]
    assert load_config().primary.password == PASSWORD


def test_setup_asks_before_replacing_saved_pi_holes(
    config_dir: Path, write_config: WriteConfig, reach: Callable[[Handler], None]
) -> None:
    reach(pi_hole_v6)
    write_config(PRIMARY, primary="old-password")

    declined = setup("n")

    assert declined.exit_code == 1
    assert f"Pi-holes are saved in {config_dir} already. Replace them?" in declined.output
    assert load_config().primary.password == "old-password"

    replaced = setup("y", "http://pi.hole", PASSWORD, "n")

    assert replaced.exit_code == 0, replaced.output
    assert load_config().primary.password == PASSWORD


def test_setup_saves_in_the_folder_config_names(tmp_path: Path, reach: Callable[[Handler], None]) -> None:
    reach(pi_hole_v6)
    directory = tmp_path / "elsewhere"

    result = CliRunner().invoke(cli, ["--config", str(directory), "setup"], input="http://pi.hole\n\nn\n")

    assert result.exit_code == 0, result.output
    assert load_config(directory=directory).primary == PiHoleConfig("http://pi.hole", "", True)


def test_setup_refuses_the_environment() -> None:
    result = CliRunner().invoke(cli, ["--env", "setup"], prog_name="gravitywell")

    assert result.exit_code == 2
    assert "gravitywell setup uses the saved Pi-holes: leave out --env, or use --config." in result.output


REPORT = ReplicationReport(
    tables=["etc/pihole/gravity.db->group", "etc/pihole/gravity.db->adlist"],
    changed=["dns.upstreams"],
    skipped=["dns.rateLimit.count"],
    gravity=GravityUpdate(output="  [✓] Done.\n", succeeded=True),
)


@pytest.fixture
def replicated(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str, bool]]:
    """Record each replication's URLs, and answer with a report."""
    calls: list[tuple[str, str, bool]] = []
    report = REPORT.model_copy()

    def replicate(primary: PiHole, secondary: PiHole, *, update_gravity: bool) -> ReplicationReport:
        calls.append((str(primary.base_url), str(secondary.base_url), update_gravity))
        return report.model_copy(update={"gravity": report.gravity if update_gravity else None})

    monkeypatch.setattr("gravitywell._cli.replicate.replicate", replicate)
    return calls


def test_replicate_makes_the_saved_secondary_a_replica_of_the_primary(
    write_config: WriteConfig, replicated: list[tuple[str, str, bool]]
) -> None:
    write_config(PRIMARY + SECONDARY, primary=PASSWORD, secondary=PASSWORD)

    result = CliRunner().invoke(cli, ["replicate"])

    assert result.exit_code == 0, result.output
    assert replicated == [("http://primary.lan/api/", "http://secondary.lan/api/", True)]
    assert result.output.splitlines() == [
        "Replicating http://primary.lan/ onto http://secondary.lan/...",
        "Restored the gravity tables: group, adlist.",
        "Changed 1 setting: dns.upstreams.",
        "Left 1 setting that an environment variable sets on the secondary, or that it doesn't have: "
        "dns.rateLimit.count.",
        "Updated the secondary's gravity.",
    ]


def test_replicate_can_leave_gravity_alone(write_config: WriteConfig, replicated: list[tuple[str, str, bool]]) -> None:
    write_config(PRIMARY + SECONDARY, primary=PASSWORD, secondary=PASSWORD)

    result = CliRunner().invoke(cli, ["replicate", "--no-gravity"])

    assert result.exit_code == 0, result.output
    assert [update_gravity for *_, update_gravity in replicated] == [False]
    assert "gravity" not in result.output.splitlines()[-1]


def test_replicate_says_when_no_setting_changed(write_config: WriteConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    write_config(PRIMARY + SECONDARY, primary=PASSWORD, secondary=PASSWORD)
    same = REPORT.model_copy(update={"changed": [], "skipped": []})
    monkeypatch.setattr("gravitywell._cli.replicate.replicate", lambda *_, **__: same)

    result = CliRunner().invoke(cli, ["replicate"])

    assert "Changed no settings: they were the same." in result.output.splitlines()


def test_replicate_fails_when_the_gravity_update_does(
    write_config: WriteConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_config(PRIMARY + SECONDARY, primary=PASSWORD, secondary=PASSWORD)
    failed = REPORT.model_copy(update={"gravity": GravityUpdate(output="  [✗] Gravity failed\n", succeeded=False)})
    monkeypatch.setattr("gravitywell._cli.replicate.replicate", lambda *_, **__: failed)

    result = CliRunner().invoke(cli, ["replicate"])

    assert result.exit_code == 1
    assert "[✗] Gravity failed" in result.output
    assert "The secondary's gravity update failed" in result.output


def test_the_gravitywell_script_runs_the_command() -> None:
    [script] = [script for script in entry_points(group="console_scripts") if script.name == "gravitywell"]

    assert script.load() is cli


def test_python_dash_m_gravitywell_runs_the_command(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["gravitywell", "--help"])
    monkeypatch.delitem(sys.modules, "gravitywell.__main__", raising=False)

    with pytest.raises(SystemExit) as exit_info:
        runpy.run_module("gravitywell", run_name="__main__")

    assert exit_info.value.code == 0
    assert {"setup", "replicate", "mcp"} <= set(capsys.readouterr().out.split())


@pytest.mark.parametrize(
    ("module", "unimported"),
    [("gravitywell", "click"), ("gravitywell._cli", "gravitywell.mcp")],
    ids=["the library doesn't load click", "the command doesn't load the MCP server"],
)
def test_imports_stay_apart(module: str, unimported: str) -> None:
    # A fresh interpreter, since this one has imported everything.
    code = f"import sys, {module}; print({unimported!r} in sys.modules)"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)  # noqa: S603

    assert result.stdout.strip() == "False"


def test_setup_shows_an_https_pi_holes_certificate_and_saves_its_key_pin(
    config_dir: Path, monkeypatch: pytest.MonkeyPatch, reach: Callable[[Handler], None]
) -> None:
    reach(pi_hole_v6)
    fetched: list[tuple[str, int]] = []
    monkeypatch.setattr(
        "gravitywell._cli.trust.fetch_certificate", lambda host, port: fetched.append((host, port)) or PIHOLE_DER
    )

    result = setup("https://192.168.1.2:8443", "y", PASSWORD, "n")

    assert result.exit_code == 0, result.output
    assert fetched == [("192.168.1.2", 8443)]
    pin = key_pin(PIHOLE_DER)
    assert f"Key pin:      {pin}" in result.output
    assert "Subject:      CN=pi.hole" in result.output
    assert f'key_pin = "{pin}"' in (config_dir / "config.toml").read_text()
    assert "verify" not in (config_dir / "config.toml").read_text()
    assert isinstance(load_config().primary.verify, ssl.SSLContext)


def test_setup_asks_how_to_check_a_certificate_you_dont_trust(
    monkeypatch: pytest.MonkeyPatch, reach: Callable[[Handler], None]
) -> None:
    reach(pi_hole_v6)
    monkeypatch.setattr("gravitywell._cli.trust.fetch_certificate", lambda host, port: PIHOLE_DER)

    result = setup("https://pi.hole", "n", "false", PASSWORD, "n")

    assert result.exit_code == 0, result.output
    assert load_config().primary.verify is False


def test_setup_asks_how_to_check_a_certificate_it_cant_fetch(
    certificates: list[tuple[str, int]], reach: Callable[[Handler], None]
) -> None:
    reach(pi_hole_v6)

    result = setup("https://pi.hole", "false", PASSWORD, "n")

    assert result.exit_code == 0, result.output
    assert certificates == [("pi.hole", 443)]
    assert "Couldn't fetch its certificate: Connection refused." in result.output
    assert load_config().primary.verify is False


def test_setup_fetches_no_certificate_for_http(
    certificates: list[tuple[str, int]], reach: Callable[[Handler], None]
) -> None:
    reach(pi_hole_v6)

    setup("http://pi.hole", PASSWORD, "n")

    assert certificates == []


def test_trust_prints_the_certificate_and_its_key_pin(monkeypatch: pytest.MonkeyPatch) -> None:
    fetched: list[tuple[str, int]] = []
    monkeypatch.setattr(
        "gravitywell._cli.trust.fetch_certificate", lambda host, port: fetched.append((host, port)) or PIHOLE_DER
    )

    result = CliRunner().invoke(cli, ["trust", "192.168.1.2"])

    assert result.exit_code == 0, result.output
    assert fetched == [("192.168.1.2", 443)]
    assert f"Key pin:      {key_pin(PIHOLE_DER)}" in result.output
    assert "Expires:      2036-12-01" in result.output
    assert "Fingerprint:  SHA256 " in result.output


@pytest.mark.parametrize(
    ("args", "address"),
    [
        (["https://pi.hole"], ("pi.hole", 443)),
        (["https://pi.hole:8443/admin"], ("pi.hole", 8443)),
        (["https://pi.hole:8443", "--port", "9443"], ("pi.hole", 9443)),
        (["[::1]"], ("::1", 443)),
        (["https://[::1]:8443"], ("::1", 8443)),
        (["pi.hole", "--port", "8443"], ("pi.hole", 8443)),
    ],
)
def test_trust_takes_a_host_or_an_https_url(
    args: list[str], address: tuple[str, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    fetched: list[tuple[str, int]] = []
    monkeypatch.setattr(
        "gravitywell._cli.trust.fetch_certificate", lambda host, port: fetched.append((host, port)) or PIHOLE_DER
    )

    result = CliRunner().invoke(cli, ["trust", *args])

    assert result.exit_code == 0, result.output
    assert fetched == [address]


@pytest.mark.parametrize("url", ["http://pi.hole", "https://", "https://pi.hole:abc"])
def test_trust_refuses_a_url_that_isnt_https(url: str) -> None:
    result = CliRunner().invoke(cli, ["trust", url])

    assert result.exit_code == 2
    assert "Give the Pi-hole's host, such as 192.168.1.2, or its https:// URL." in result.output
