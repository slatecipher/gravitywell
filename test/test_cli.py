import json
import runpy
import shutil
import ssl
import subprocess  # noqa: S404 - checks imports in a fresh interpreter
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from importlib.metadata import entry_points
from pathlib import Path
from typing import Any

import httpx2
import pytest
from click.testing import CliRunner, Result
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding
from cryptography.x509.oid import NameOID

from gravitywell import PiHole
from gravitywell._cli import cli
from gravitywell.config import PiHoleConfig, load_config
from gravitywell.models import GravityUpdate, ReplicationReport
from gravitywell.tls import key_pin

CA_FILE = Path(__file__).parent / "data" / "ca.pem"


def _pihole_der() -> bytes:
    # A certificate for `pi.hole`, made for this run: what `trust` fetches.
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "pi.hole")])
    start, end = datetime(2026, 12, 1, tzinfo=UTC), datetime(2036, 12, 1, tzinfo=UTC)
    builder = x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
    builder = builder.serial_number(1).not_valid_before(start).not_valid_after(end)
    return builder.sign(key, hashes.SHA256()).public_bytes(Encoding.DER)


PIHOLE_DER = _pihole_der()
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


def test_setup_asks_before_updating_saved_pi_holes(
    config_dir: Path, write_config: WriteConfig, reach: Callable[[Handler], None]
) -> None:
    reach(pi_hole_v6)
    write_config(PRIMARY, primary="old-password")

    declined = setup("n")

    assert declined.exit_code == 1
    assert f"Pi-holes are saved in {config_dir}. Update them? [Y/n]" in declined.output
    assert load_config().primary.password == "old-password"

    updated = setup("y", "http://pi.hole", PASSWORD, "n")

    assert updated.exit_code == 0, updated.output
    assert load_config().primary == PiHoleConfig("http://pi.hole", PASSWORD, True)


@pytest.fixture
def logins(reach: Callable[[Handler], None]) -> list[str]:
    """Answer as a Pi-hole v6 does, recording each login's password."""
    passwords: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        if request.method == "POST" and request.url.path == "/api/auth":
            passwords.append(json.loads(request.content)["password"])
        return pi_hole_v6(request)

    reach(handler)
    return passwords


@pytest.fixture
def served(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, int]]:
    """Fetch the Pi-hole's certificate, `PIHOLE_DER`, recording each fetch."""
    fetched: list[tuple[str, int]] = []
    monkeypatch.setattr(
        "gravitywell._cli.trust.fetch_certificate", lambda host, port: fetched.append((host, port)) or PIHOLE_DER
    )
    return fetched


SAVED_PIN = key_pin(PIHOLE_DER)
OTHER_PIN = "lVa7muR1vGCS4h1i5945dv8K7r8cwExEwS1MQ/e2p68="
PINNED = f'[primary]\nurl = "https://192.168.1.2"\nkey_pin = "{SAVED_PIN}"\n'


def test_setup_keeps_each_saved_answer_you_press_enter_for(
    config_dir: Path, write_config: WriteConfig, logins: list[str], served: list[tuple[str, int]]
) -> None:
    write_config(PINNED + SECONDARY, primary="saved-primary", secondary="saved-secondary")
    before = (config_dir / "config.toml").read_text(), (config_dir / "credentials.toml").read_text()

    # Update them, then Enter for every question: URL, password, keep the
    # secondary, its URL and password.
    result = setup("", "", "", "", "", "")

    assert result.exit_code == 0, result.output
    assert "URL, such as http://pi.hole [https://192.168.1.2]:" in result.output
    assert "Its key matches the saved pin." in result.output
    assert "Trust its key" not in result.output
    assert logins == ["saved-primary", "saved-secondary"]
    assert "saved-primary" not in result.output
    after = (config_dir / "config.toml").read_text(), (config_dir / "credentials.toml").read_text()
    assert load_config().secondary == PiHoleConfig("http://secondary.lan", "saved-secondary", True)
    assert [line for line in after[0].splitlines() if "=" in line] == [
        line for line in before[0].splitlines() if "=" in line
    ]
    assert "saved-secondary" in after[1]


def test_setup_asks_to_trust_a_key_that_changed(
    config_dir: Path, write_config: WriteConfig, logins: list[str], served: list[tuple[str, int]]
) -> None:
    write_config(PINNED.replace(SAVED_PIN, OTHER_PIN), primary="saved-primary")

    result = setup("", "", "y", "", "n")

    assert result.exit_code == 0, result.output
    assert f"Its key doesn't match the saved pin, {OTHER_PIN}: the Pi-hole may have renewed" in result.output
    assert f'key_pin = "{SAVED_PIN}"' in (config_dir / "config.toml").read_text()


def test_setup_keeps_a_saved_pin_when_it_cant_fetch_the_certificate(
    config_dir: Path, write_config: WriteConfig, logins: list[str]
) -> None:
    write_config(PINNED, primary="saved-primary")

    result = setup("", "", "", "n")

    assert result.exit_code == 0, result.output
    assert "Keeping the saved key pin." in result.output
    assert f'key_pin = "{SAVED_PIN}"' in (config_dir / "config.toml").read_text()


def test_setup_keeps_a_saved_ca_file_as_written(
    config_dir: Path, write_config: WriteConfig, logins: list[str], served: list[tuple[str, int]]
) -> None:
    shutil.copy(CA_FILE, config_dir / "ca.pem")
    write_config('[primary]\nurl = "https://pi.hole"\nverify = "ca.pem"\n', primary="saved-primary")

    # Update, keep the URL, don't trust the key, keep the CA file and password.
    result = setup("", "", "n", "", "", "n")

    assert result.exit_code == 0, result.output
    assert "Check its certificate: true, false, or a CA file [ca.pem]:" in result.output
    assert 'verify = "ca.pem"' in (config_dir / "config.toml").read_text()


def test_setup_drops_the_secondary_you_dont_keep(write_config: WriteConfig, logins: list[str]) -> None:
    write_config(PRIMARY + SECONDARY, primary="saved-primary", secondary="saved-secondary")

    result = setup("", "", "", "n")

    assert result.exit_code == 0, result.output
    assert load_config().secondary is None


def test_setup_pihole_updates_only_that_pi_hole(config_dir: Path, write_config: WriteConfig, logins: list[str]) -> None:
    write_config(PRIMARY + SECONDARY, primary="saved-primary", secondary="saved-secondary")

    result = CliRunner().invoke(cli, ["setup", "--pihole", "secondary"], input="\nnew-password\n")

    assert result.exit_code == 0, result.output
    assert "The primary Pi-hole" not in result.output
    assert logins == ["new-password"]
    configs = load_config()
    assert (configs.primary.password, configs.secondary and configs.secondary.password) == (
        "saved-primary",
        "new-password",
    )


def test_setup_pihole_adds_a_secondary(write_config: WriteConfig, logins: list[str]) -> None:
    write_config(PRIMARY, primary="saved-primary")

    result = CliRunner().invoke(cli, ["setup", "--pihole", "secondary"], input="http://pi-2.lan\nsecond\n")

    assert result.exit_code == 0, result.output
    assert load_config().secondary == PiHoleConfig("http://pi-2.lan", "second", True)


def test_setup_pihole_needs_saved_pi_holes(config_dir: Path) -> None:
    result = CliRunner().invoke(cli, ["setup", "--pihole", "primary"])

    assert result.exit_code == 2
    assert f"No Pi-hole is saved in {config_dir}: run `gravitywell setup` first." in result.output


def test_setup_offers_to_replace_saved_files_it_cant_read(
    config_dir: Path, write_config: WriteConfig, logins: list[str]
) -> None:
    # gravitywell 0.7 saved the passwords in primary.env: no credentials.toml.
    write_config(PRIMARY)

    result = setup("y", "http://pi.hole", PASSWORD, "n")

    assert result.exit_code == 0, result.output
    assert "Can't read " in result.output
    assert f"Replace the Pi-holes saved in {config_dir}? [y/N]" in result.output
    assert load_config().primary.password == PASSWORD


def trust(*args: str, answers: str | None = None) -> Result:
    return CliRunner().invoke(cli, ["trust", *args], input=answers, prog_name="gravitywell")


def test_trust_save_pins_a_saved_pi_hole_and_keeps_the_rest(
    config_dir: Path, write_config: WriteConfig, served: list[tuple[str, int]]
) -> None:
    write_config(
        '[primary]\nurl = "https://192.168.1.2:8443"\nverify = false\n' + SECONDARY,
        primary="saved-primary",
        secondary="saved-secondary",
    )

    result = trust("--save", "primary", answers="y\n")

    assert result.exit_code == 0, result.output
    assert served == [("192.168.1.2", 8443)]
    assert f"Saved the primary's key pin in {config_dir / 'config.toml'}." in result.output
    config = (config_dir / "config.toml").read_text()
    assert f'key_pin = "{SAVED_PIN}"' in config
    assert "verify = false" not in config
    configs = load_config()
    assert (configs.primary.password, configs.secondary) == (
        "saved-primary",
        PiHoleConfig("http://secondary.lan", "saved-secondary", True),
    )


def test_trust_save_replaces_a_pin_that_changed(
    config_dir: Path, write_config: WriteConfig, served: list[tuple[str, int]]
) -> None:
    write_config(PINNED.replace(SAVED_PIN, OTHER_PIN), primary="saved-primary")

    result = trust("--save", "primary", answers="y\n")

    assert result.exit_code == 0, result.output
    assert f"Its key doesn't match the saved pin, {OTHER_PIN}" in result.output
    assert f'key_pin = "{SAVED_PIN}"' in (config_dir / "config.toml").read_text()


@pytest.mark.parametrize(
    ("config", "answer", "message"),
    [(PINNED, "", "Its key matches the saved pin."), (PINNED.replace(SAVED_PIN, OTHER_PIN), "n\n", "Saved nothing.")],
    ids=["matches", "declined"],
)
def test_trust_save_leaves_the_files_as_they_were(
    config: str,
    answer: str,
    message: str,
    config_dir: Path,
    write_config: WriteConfig,
    served: list[tuple[str, int]],
) -> None:
    write_config(config, primary="saved-primary")
    before = (config_dir / "config.toml").read_text()

    result = trust("--save", "primary", answers=answer)

    assert result.exit_code == 0, result.output
    assert message in result.output
    assert (config_dir / "config.toml").read_text() == before


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--save", "secondary"], "No secondary is saved: save one with `gravitywell setup --pihole secondary`."),
        (["--save", "primary", "pi.hole"], "Give HOST or --save, not both"),
        ([], "Give the Pi-hole's HOST, or --save primary or --save secondary"),
    ],
    ids=["no secondary", "both", "neither"],
)
def test_trust_says_what_to_give(
    args: list[str], message: str, write_config: WriteConfig, served: list[tuple[str, int]]
) -> None:
    write_config(PINNED, primary="saved-primary")

    result = trust(*args)

    assert result.exit_code == 2
    assert message in result.output
    assert served == []


def test_trust_save_refuses_a_saved_pi_hole_without_https(write_config: WriteConfig) -> None:
    write_config(PRIMARY, primary="saved-primary")

    result = trust("--save", "primary")

    assert result.exit_code == 2
    assert "The saved primary, http://primary.lan, doesn't use HTTPS" in result.output


def test_trust_save_refuses_the_environment() -> None:
    result = CliRunner().invoke(cli, ["--env", "trust", "--save", "primary"], prog_name="gravitywell")

    assert result.exit_code == 2
    assert "uses the saved Pi-holes: leave out --env" in result.output


def test_trust_says_when_it_cant_fetch_the_certificate(certificates: list[tuple[str, int]]) -> None:
    result = trust("192.168.1.2")

    assert result.exit_code == 1
    assert "Error: Couldn't fetch the certificate of 192.168.1.2:443: Connection refused." in result.output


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


def test_trust_save_pins_the_secondary(
    config_dir: Path, write_config: WriteConfig, served: list[tuple[str, int]]
) -> None:
    write_config(
        PRIMARY + '[secondary]\nurl = "https://192.168.1.3"\nverify = true\n',
        primary="saved-primary",
        secondary="saved-secondary",
    )

    result = trust("--save", "secondary", answers="y\n")

    assert result.exit_code == 0, result.output
    assert served == [("192.168.1.3", 443)]
    assert load_config().primary == PiHoleConfig("http://primary.lan", "saved-primary", True)
    assert (
        f'[secondary]\nurl = "https://192.168.1.3"\nkey_pin = "{SAVED_PIN}"' in (config_dir / "config.toml").read_text()
    )
