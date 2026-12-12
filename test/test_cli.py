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
from gravitywell._tokens import hash_token, save_tokens
from gravitywell.config import PiHoleConfig, TokenConfig, load_config, load_tokens
from gravitywell.models import GravityUpdate, ReplicationReport

CA_FILE = Path(__file__).parent / "data" / "ca.pem"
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
def reach(monkeypatch: pytest.MonkeyPatch) -> Callable[[Handler], None]:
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
    assert f"Saved config.toml and primary.env in {config_dir}." in result.output
    assert load_config() == PiHoleConfig("http://pi.hole", password, True)


def test_setup_saves_a_secondary(config_dir: Path, reach: Callable[[Handler], None]) -> None:
    reach(pi_hole_v6)

    result = setup("http://primary.lan", PASSWORD, "y", "https://pi.hole", "secondary-password", "false")

    assert result.exit_code == 0, result.output
    assert f"Saved config.toml, primary.env and secondary.env in {config_dir}." in result.output
    assert load_config("secondary") == PiHoleConfig("https://pi.hole", "secondary-password", False)


def test_setup_checks_an_https_certificate_by_default(reach: Callable[[Handler], None]) -> None:
    reach(pi_hole_v6)

    # An empty answer takes the default.
    result = setup("https://pi.hole", PASSWORD, "", "n")

    assert result.exit_code == 0, result.output
    assert load_config().verify is True


def test_setup_never_shows_the_password(reach: Callable[[Handler], None]) -> None:
    reach(pi_hole_v6)

    result = setup("http://pi.hole", PASSWORD, "n")

    assert (result.exit_code, PASSWORD in result.output) == (0, False)


def test_setup_asks_again_for_a_url_that_isnt_one(reach: Callable[[Handler], None]) -> None:
    reach(pi_hole_v6)

    result = setup("pi.hole", "http://pi.hole", PASSWORD, "n")

    assert "Give an http:// or https:// URL, such as http://pi.hole." in result.output
    assert load_config().url == "http://pi.hole"


def test_setup_saves_a_ca_file_as_an_absolute_path(
    config_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reach: Callable[[Handler], None]
) -> None:
    reach(pi_hole_v6)
    monkeypatch.chdir(tmp_path)
    shutil.copy(CA_FILE, tmp_path / "ca.pem")

    result = setup("https://pi.hole", PASSWORD, "ca.pem", "n")

    assert result.exit_code == 0, result.output
    assert f'verify = "{(tmp_path / "ca.pem").resolve()}"' in (config_dir / "config.toml").read_text()
    assert isinstance(load_config().verify, ssl.SSLContext)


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

    result = setup("https://pi.hole", PASSWORD, answer, "false", "n")

    assert f"Error: {message}{(tmp_path / answer).resolve()}" in result.output
    assert load_config().verify is False


@pytest.mark.parametrize(
    ("handler", "problem"),
    [
        pytest.param(failing("/api/auth", REFUSED), "The Pi-hole refused the password.", id="refused"),
        pytest.param(
            failing("/api/info/version", httpx2.Response(500, json={"error": {"message": "Database locked"}})),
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
    assert load_config() == PiHoleConfig("http://pi.hole", PASSWORD, True)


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
    assert load_config().password == PASSWORD


def test_setup_asks_before_replacing_saved_pi_holes(
    config_dir: Path, write_config: WriteConfig, reach: Callable[[Handler], None]
) -> None:
    reach(pi_hole_v6)
    write_config(PRIMARY, primary="old-password")

    declined = setup("n")

    assert declined.exit_code == 1
    assert f"Pi-holes are saved in {config_dir} already. Replace them?" in declined.output
    assert load_config().password == "old-password"

    replaced = setup("y", "http://pi.hole", PASSWORD, "n")

    assert replaced.exit_code == 0, replaced.output
    assert load_config().password == PASSWORD


def test_setup_removes_the_password_of_a_secondary_it_no_longer_saves(
    config_dir: Path, write_config: WriteConfig, reach: Callable[[Handler], None]
) -> None:
    reach(pi_hole_v6)
    write_config(PRIMARY + SECONDARY, primary="old-password", secondary="old-password")

    result = setup("y", "http://pi.hole", PASSWORD, "n")

    assert "Removed secondary.env, the password of the secondary saved before." in result.output
    assert not (config_dir / "secondary.env").exists()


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
        "Replicating http://primary.lan onto http://secondary.lan...",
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


@pytest.mark.parametrize(
    ("config", "message"),
    [
        pytest.param(None, "No Pi-hole is saved: save one with `gravitywell setup`.", id="nothing saved"),
        pytest.param(PRIMARY, "No secondary Pi-hole is saved: add one with `gravitywell setup`.", id="no secondary"),
        pytest.param(PRIMARY + SECONDARY, "Can't read ", id="a password file missing"),
    ],
)
def test_replicate_needs_both_pi_holes_saved(
    config: str | None, message: str, write_config: WriteConfig, replicated: list[tuple[str, str, bool]]
) -> None:
    if config is not None:
        write_config(config, primary=PASSWORD)

    result = CliRunner().invoke(cli, ["replicate"])

    assert (result.exit_code != 0, message in result.output, replicated) == (True, True, [])


@pytest.mark.parametrize(
    ("error", "message"),
    [
        pytest.param(
            httpx2.HTTPStatusError(
                "Forbidden",
                request=httpx2.Request("POST", "http://secondary.lan/api/teleporter"),
                response=httpx2.Response(403, json={"error": {"message": "Forbidden"}}),
            ),
            "http://secondary.lan/ answered 403 (Forbidden). With application passwords, both Pi-holes need "
            "webserver.api.app_sudo on.",
            id="refused",
        ),
        pytest.param(
            httpx2.ConnectError(
                "Connection refused", request=httpx2.Request("GET", "http://primary.lan/api/teleporter")
            ),
            "Couldn't reach http://primary.lan/: Connection refused.",
            id="unreachable",
        ),
        pytest.param(
            TimeoutError("The secondary didn't restart within 60 seconds of the restore."),
            "The secondary didn't restart within 60 seconds of the restore.",
            id="no restart",
        ),
    ],
)
def test_replicate_says_what_went_wrong(
    error: Exception, message: str, write_config: WriteConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_config(PRIMARY + SECONDARY, primary=PASSWORD, secondary=PASSWORD)

    def replicate(*_: object, **__: object) -> ReplicationReport:
        raise error

    monkeypatch.setattr("gravitywell._cli.replicate.replicate", replicate)

    result = CliRunner().invoke(cli, ["replicate"])

    assert (result.exit_code, message in result.output) == (1, True)


def token(*args: str) -> Result:
    return CliRunner().invoke(cli, ["token", *args])


def test_token_add_saves_a_token_s_hash_and_prints_the_token_last() -> None:
    result = token("add", "guest", "--access", "write", "--areas", "stats, dns,stats")

    assert result.exit_code == 0, result.output
    # The token is the last line, alone on standard output.
    printed = result.stdout.splitlines()[-1]
    assert load_tokens() == [TokenConfig("guest", hash_token(printed), "write", ("stats", "dns"))]
    assert "write access to stats, dns" in result.output


def test_token_add_gives_read_access_to_every_area_by_default() -> None:
    result = token("add", "guest")

    assert result.exit_code == 0, result.output
    [saved] = load_tokens()
    assert (saved.access, saved.areas) == ("read", None)


@pytest.mark.parametrize(
    ("args", "message"),
    [
        pytest.param(["add", "al ice"], "Use up to 64 letters, digits, - and _.", id="name"),
        pytest.param(["add", "bob", "--areas", "stats,nope"], "Unknown areas: nope. The areas are", id="area"),
        pytest.param(["add", "bob", "--areas", ","], "Give at least one area.", id="no area"),
        pytest.param(["add", "alice"], "A token for alice is saved already", id="taken"),
        pytest.param(["remove", "bob"], "No token for bob is saved.", id="not saved"),
    ],
)
def test_token_refuses_what_it_cannot_do_and_changes_nothing(args: list[str], message: str) -> None:
    alice = TokenConfig("alice", hash_token("alice-token"), "read")
    save_tokens([alice])

    result = token(*args)

    assert (result.exit_code, message in result.output, load_tokens()) == (2, True, [alice])


def test_token_list_shows_names_levels_and_areas_never_tokens() -> None:
    save_tokens(
        [
            TokenConfig("alice", hash_token("alice-token"), "destructive"),
            TokenConfig("guest", hash_token("guest-token"), "read", ("insights", "stats")),
        ]
    )

    result = token("list")

    assert result.output == "alice  destructive  every area\nguest  read         insights, stats\n"


def test_token_list_says_whether_the_server_needs_a_token() -> None:
    assert "serves without them" in token("list").output

    save_tokens([])

    assert "refuses every request" in token("list").output


def test_token_remove_removes_one_and_warns_when_none_is_left() -> None:
    save_tokens([TokenConfig("alice", hash_token("a"), "read"), TokenConfig("bob", hash_token("b"), "read")])

    first = token("remove", "alice")
    last = token("remove", "bob")

    assert (first.exit_code, "refuses every request" in first.output) == (0, False)
    assert (last.exit_code, "refuses every request" in last.output) == (0, True)
    assert load_tokens() == []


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
    assert {"setup", "replicate", "mcp", "token"} <= set(capsys.readouterr().out.split())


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
