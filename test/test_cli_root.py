import os
import ssl
from collections.abc import Callable, Iterator
from pathlib import Path

import click
import httpx2
import pytest
from click.testing import CliRunner, Result
from clientx import StatusError

from gravitywell import PiHole
from gravitywell._cli import cli
from gravitywell._cli.pi_holes import PiHoles, pass_pi_holes
from gravitywell.models import ErrorResponse, SessionResponse

PRIMARY = '[primary]\nurl = "http://primary.lan"\nverify = true\n'
SECONDARY = '[secondary]\nurl = "http://secondary.lan"\nverify = true\n'
ENV = {"PIHOLE_URL": "http://env.lan", "PIHOLE_PASSWORD": "env-password", "PIHOLE_VERIFY": None, "PIHOLE_KEY_PIN": None}
SECONDARY_ENV = {"PIHOLE_SECONDARY_URL": "http://env-2.lan", "PIHOLE_SECONDARY_PASSWORD": "env-password-2"}
PIN = "e2TX6BOtt4lpKg72nUFCeZ03r6FZiZGM4rzTTKDlwFI="
# conftest.py's `write_config` fixture.
type WriteConfig = Callable[..., None]
type Action = Callable[[PiHoles], object]
type Probe = Callable[..., Result]

# Nothing is read from, or saved in, the real folder.
pytestmark = pytest.mark.usefixtures("config_dir")


@pytest.fixture
def probe() -> Iterator[Probe]:
    """Run `gravitywell [ROOT OPTIONS] probe`, a subcommand that calls `action`.

    It echoes what `action` returns, given the subcommand's `PiHoles`. The
    environment holds none of `PIHOLE_URL`, `PIHOLE_PASSWORD`, `PIHOLE_VERIFY`
    and `PIHOLE_KEY_PIN` unless `env` sets them.
    """
    actions: list[Action] = []

    @click.command(name="probe")
    @pass_pi_holes
    def probe_command(pi_holes: PiHoles) -> None:
        click.echo(actions[-1](pi_holes))

    def run(action: Action, *root_options: str, env: dict[str, str | None] | None = None) -> Result:
        actions.append(action)
        return CliRunner().invoke(
            cli, [*root_options, "probe"], env=dict.fromkeys(ENV | SECONDARY_ENV) | (env or {}), prog_name="gravitywell"
        )

    cli.add_command(probe_command)
    yield run
    del cli.commands["probe"]


def primary_url(pi_holes: PiHoles) -> str:
    api = pi_holes.primary()
    return f"{api.base_url} {api.auth._password}"  # pyright: ignore[reportAttributeAccessIssue]


def test_the_saved_primary_is_used_by_default(write_config: WriteConfig, probe: Probe) -> None:
    write_config(PRIMARY, primary="saved-password")

    result = probe(primary_url, env=ENV)

    assert result.output == "http://primary.lan/api/ saved-password\n", result.output


def test_config_reads_the_folder_given(tmp_path: Path, probe: Probe) -> None:
    (tmp_path / "config.toml").write_text(PRIMARY.replace("primary.lan", "elsewhere.lan"), encoding="utf-8")
    (tmp_path / "credentials.toml").write_text('[primary]\npassword = "elsewhere"\n', encoding="utf-8")

    result = probe(primary_url, "--config", str(tmp_path))

    assert result.output == "http://elsewhere.lan/api/ elsewhere\n", result.output


def test_env_uses_the_pi_hole_the_environment_names(write_config: WriteConfig, probe: Probe) -> None:
    write_config(PRIMARY, primary="saved-password")

    result = probe(primary_url, "--env", env=ENV)

    assert result.output == "http://env.lan/api/ env-password\n", result.output


def test_an_env_file_is_read_as_written_and_variables_already_set_win(tmp_path: Path, probe: Probe) -> None:
    env_file = tmp_path / "pi.env"
    env_file.write_text("PIHOLE_URL=http://file.lan\nPIHOLE_PASSWORD='pass $word ${HOME}'\n", encoding="utf-8")

    from_file = probe(primary_url, "--env-file", str(env_file))
    overridden = probe(primary_url, "--env-file", str(env_file), env={"PIHOLE_URL": "http://set.lan"})

    assert from_file.output == "http://file.lan/api/ pass $word ${HOME}\n", from_file.output
    assert overridden.output == "http://set.lan/api/ pass $word ${HOME}\n", overridden.output


def test_an_env_file_leaves_the_environment_as_it_was(tmp_path: Path, probe: Probe) -> None:
    env_file = tmp_path / "pi.env"
    env_file.write_text("PIHOLE_URL=http://file.lan\nPIHOLE_PASSWORD=secret\n", encoding="utf-8")

    def password_in_the_environment(pi_holes: PiHoles) -> str:
        pi_holes.primary()
        return repr(os.environ.get("PIHOLE_PASSWORD"))

    result = probe(password_in_the_environment, "--env-file", str(env_file))

    assert result.output == "None\n", result.output


@pytest.mark.parametrize("option", ["--env", "--env-file"])
def test_the_environment_and_a_config_folder_dont_mix(option: str, tmp_path: Path, probe: Probe) -> None:
    env_file = tmp_path / "pi.env"
    env_file.touch()
    args = [option] if option == "--env" else [option, str(env_file)]

    result = probe(primary_url, *args, "--config", str(tmp_path))

    assert result.exit_code == 2
    assert f"{option} names a Pi-hole of its own: leave out --config." in result.output


@pytest.mark.parametrize(
    ("env", "message"),
    [
        pytest.param({"PIHOLE_URL": None}, "Set PIHOLE_URL to the Pi-hole's URL", id="no url"),
        pytest.param({"PIHOLE_URL": "pi.hole"}, "PIHOLE_URL must be an http:// or https:// URL", id="not a url"),
        pytest.param({"PIHOLE_PASSWORD": None}, "Set PIHOLE_PASSWORD", id="no password"),
        pytest.param(
            {"PIHOLE_VERIFY": "/no/such/ca.pem"},
            "Can't read /no/such/ca.pem: No such file or directory (PIHOLE_VERIFY).",
            id="no ca",
        ),
        pytest.param({"PIHOLE_VERIFY": __file__}, "PIHOLE_VERIFY: Can't load the CA file", id="not a ca"),
        pytest.param({"PIHOLE_KEY_PIN": "abc"}, "PIHOLE_KEY_PIN: Not a SHA-256 key pin", id="not a pin"),
        pytest.param(
            {"PIHOLE_KEY_PIN": PIN, "PIHOLE_VERIFY": "true"},
            "Set PIHOLE_KEY_PIN or PIHOLE_VERIFY, not both.",
            id="both",
        ),
    ],
)
def test_env_says_what_to_fix_in_the_environment(env: dict[str, str | None], message: str, probe: Probe) -> None:
    result = probe(primary_url, "--env", env=ENV | env)

    assert result.exit_code == 2
    assert message in result.output


@pytest.mark.parametrize(("value", "verify"), [("", True), ("yes", True), ("false", False), ("no", False)])
def test_env_reads_pihole_verify(value: str, verify: bool, monkeypatch: pytest.MonkeyPatch, probe: Probe) -> None:
    passed: list[object] = []

    def pi_hole(url: str, *, auth: object, verify: object) -> PiHole:
        passed.append(verify)
        return PiHole(url, auth=auth, verify=verify)  # pyright: ignore[reportArgumentType]

    monkeypatch.setattr("gravitywell._cli.pi_holes.PiHole", pi_hole)

    probe(primary_url, "--env", env=ENV | {"PIHOLE_VERIFY": value})

    assert passed == [verify]


def test_nothing_saved_says_how_to_save_and_where(config_dir: Path, probe: Probe) -> None:
    result = probe(primary_url)

    assert result.exit_code == 2
    assert f"No Pi-hole is saved in {config_dir}: save one with `gravitywell setup`" in result.output


def test_a_wrong_saved_file_is_named(config_dir: Path, write_config: WriteConfig, probe: Probe) -> None:
    write_config('[primary]\nurl = "pi.hole"\nverify = true\n', primary="saved-password")

    result = probe(primary_url)

    assert result.exit_code == 1
    assert f"url in [primary] of {config_dir / 'config.toml'}" in result.output


def test_a_saved_file_that_cant_be_read_is_named(config_dir: Path, write_config: WriteConfig, probe: Probe) -> None:
    write_config(PRIMARY)  # without credentials.toml

    result = probe(primary_url)

    assert result.exit_code == 1
    assert f"Can't read {config_dir / 'credentials.toml'}" in result.output
    assert "Passwords are saved in credentials.toml now, not in primary.env and secondary.env" in result.output


def test_nothing_is_read_until_a_subcommand_asks(write_config: WriteConfig, probe: Probe) -> None:
    write_config("[primary\n")

    result = probe(lambda _: "asked for nothing")

    assert result.output == "asked for nothing\n", result.output


def test_the_clients_close_when_the_subcommand_ends(write_config: WriteConfig, probe: Probe) -> None:
    write_config(PRIMARY + SECONDARY, primary="saved-password", secondary="saved-password")
    clients: list[PiHole] = []

    probe(lambda pi_holes: clients.extend(pi_holes.pair()))

    assert [client.is_closed for client in clients] == [True, True]


def test_pair_gives_the_primary_then_the_secondary(write_config: WriteConfig, probe: Probe) -> None:
    write_config(PRIMARY + SECONDARY, primary="saved-password", secondary="saved-password")

    result = probe(lambda pi_holes: [str(api.base_url) for api in pi_holes.pair()])

    assert result.output == "['http://primary.lan/api/', 'http://secondary.lan/api/']\n", result.output


@pytest.mark.parametrize(
    ("args", "config", "message"),
    [
        pytest.param([], PRIMARY, "gravitywell probe needs a secondary: save one", id="no secondary saved"),
        pytest.param(["--env"], None, "gravitywell probe needs a secondary: set PIHOLE_SECONDARY_URL and", id="env"),
    ],
)
def test_pair_needs_a_secondary(
    args: list[str], config: str | None, message: str, write_config: WriteConfig, probe: Probe
) -> None:
    if config is not None:
        write_config(config, primary="saved-password")

    result = probe(lambda pi_holes: pi_holes.pair(), *args, env=ENV)

    assert result.exit_code == 2
    assert message in result.output


def test_env_names_a_secondary_with_its_own_password(probe: Probe) -> None:
    def both(pi_holes: PiHoles) -> list[str]:
        return [f"{api.base_url} {api.auth._password}" for api in pi_holes.pair()]  # pyright: ignore[reportAttributeAccessIssue]

    result = probe(both, "--env", env=ENV | SECONDARY_ENV)

    assert result.output == "['http://env.lan/api/ env-password', 'http://env-2.lan/api/ env-password-2']\n"


def test_empty_secondary_variables_name_none(probe: Probe) -> None:
    result = probe(
        lambda pi_holes: repr(pi_holes.for_server("primary")[1]), "--env", env=ENV | dict.fromkeys(SECONDARY_ENV, "")
    )

    assert result.output == "None\n", result.output


@pytest.mark.parametrize(
    ("env", "message"),
    [
        pytest.param({"PIHOLE_SECONDARY_URL": None}, "Set PIHOLE_SECONDARY_URL to the secondary", id="no url"),
        pytest.param({"PIHOLE_SECONDARY_PASSWORD": None}, "Set PIHOLE_SECONDARY_PASSWORD", id="no password"),
        pytest.param({"PIHOLE_SECONDARY_KEY_PIN": "abc"}, "PIHOLE_SECONDARY_KEY_PIN: Not a", id="not a pin"),
        pytest.param({"PIHOLE_SECONDARY_VERIFY": "/no/ca"}, "Can't read /no/ca: No such file", id="no ca"),
    ],
)
def test_env_says_what_to_fix_in_the_secondary_s(env: dict[str, str | None], message: str, probe: Probe) -> None:
    result = probe(primary_url, "--env", env=ENV | SECONDARY_ENV | env)

    assert result.exit_code == 2
    assert message in result.output


def test_the_folder_is_the_saved_one_and_not_the_environment_s(config_dir: Path, probe: Probe) -> None:
    saved = probe(lambda pi_holes: pi_holes.directory)
    from_env = probe(lambda pi_holes: pi_holes.directory, "--env", env=ENV)

    assert saved.output == f"{config_dir}\n", saved.output
    assert "gravitywell probe uses the saved Pi-holes: leave out --env, or use --config." in from_env.output


@pytest.mark.parametrize(
    ("pihole", "config", "served"),
    [
        pytest.param("primary", PRIMARY + SECONDARY, "http://primary.lan/api/ http://secondary.lan/api/", id="both"),
        pytest.param("primary", PRIMARY, "http://primary.lan/api/ None", id="primary alone"),
        pytest.param("secondary", PRIMARY + SECONDARY, "http://secondary.lan/api/ None", id="secondary alone"),
    ],
)
def test_the_server_gets_the_pi_hole_to_serve_and_one_to_replicate_onto(
    pihole: str, config: str, served: str, write_config: WriteConfig, probe: Probe
) -> None:
    write_config(config, primary="saved-password", secondary="saved-password")

    def serve(pi_holes: PiHoles) -> str:
        api, replica = pi_holes.for_server("primary" if pihole == "primary" else "secondary")
        return f"{api.base_url} {None if replica is None else replica.base_url}"

    result = probe(serve)

    assert result.output == f"{served}\n", result.output


@pytest.mark.parametrize(
    ("args", "config", "message"),
    [
        pytest.param([], PRIMARY, "There's no secondary to serve: save one with `gravitywell setup`.", id="none saved"),
        pytest.param(["--env"], None, "There's no secondary to serve: set PIHOLE_SECONDARY_URL and", id="env"),
    ],
)
def test_the_server_needs_a_secondary_to_serve_it(
    args: list[str], config: str | None, message: str, write_config: WriteConfig, probe: Probe
) -> None:
    if config is not None:
        write_config(config, primary="saved-password")

    result = probe(lambda pi_holes: pi_holes.for_server("secondary"), *args, env=ENV)

    assert result.exit_code == 2
    assert message in result.output


REQUEST = httpx2.Request("PATCH", "https://pi.lan/api/config?detailed=true")


@pytest.mark.parametrize(
    ("error", "message"),
    [
        pytest.param(
            StatusError(
                "Forbidden",
                request=REQUEST,
                response=httpx2.Response(403),
                body=ErrorResponse.model_validate(
                    {
                        "error": {"key": "forbidden", "message": "Unable to change configuration", "hint": None},
                        "took": 0,
                    }
                ),
            ),
            "https://pi.lan/ answered 403 (Unable to change configuration). With an application password, the "
            "Pi-hole needs webserver.api.app_sudo on.",
            id="refused",
        ),
        pytest.param(
            StatusError(
                "Unauthorized",
                request=httpx2.Request("POST", "https://pi.lan/api/auth"),
                response=httpx2.Response(401),
                body=SessionResponse.model_validate(
                    {
                        "session": {"sid": None, "message": "password incorrect"},
                        "took": 0,
                    }
                ),
            ),
            "https://pi.lan/ answered 401 (password incorrect).",
            id="login refused",
        ),
        pytest.param(
            StatusError("Bad gateway", request=REQUEST, response=httpx2.Response(502), body=None),
            "https://pi.lan/ answered 502 (Bad Gateway).",
            id="body not the Pi-hole's",
        ),
        pytest.param(
            httpx2.HTTPStatusError("Server error", request=REQUEST, response=httpx2.Response(500, text="oops")),
            "https://pi.lan/ answered 500 (Internal Server Error).",
            id="no reason given",
        ),
        pytest.param(
            httpx2.ConnectError("Connection refused", request=REQUEST),
            "Couldn't reach https://pi.lan/: Connection refused.",
            id="unreachable",
        ),
        pytest.param(
            httpx2.ReadTimeout("", request=REQUEST), "Couldn't reach https://pi.lan/: ReadTimeout.", id="no message"
        ),
        pytest.param(
            TimeoutError("The secondary didn't restart within 60 seconds of the restore."),
            "The secondary didn't restart within 60 seconds of the restore.",
            id="took too long",
        ),
    ],
)
def test_a_pi_hole_s_error_says_what_went_wrong_without_the_request_s_path(
    error: Exception, message: str, probe: Probe
) -> None:
    def fail(_: PiHoles) -> None:
        raise error

    result = probe(fail)

    assert result.exit_code == 1
    assert result.output == f"Error: {message}\n"


def test_other_errors_go_through(probe: Probe) -> None:
    def fail(_: PiHoles) -> None:
        raise KeyError("a bug")

    result = probe(fail)

    assert isinstance(result.exception, KeyError)


def test_env_pins_pihole_key_pin(monkeypatch: pytest.MonkeyPatch, probe: Probe) -> None:
    passed: list[object] = []

    def pi_hole(url: str, *, auth: object, verify: object) -> PiHole:
        passed.append(verify)
        return PiHole(url, auth=auth, verify=verify)  # pyright: ignore[reportArgumentType]

    monkeypatch.setattr("gravitywell._cli.pi_holes.PiHole", pi_hole)

    result = probe(primary_url, "--env", env=ENV | {"PIHOLE_KEY_PIN": PIN})

    assert result.exit_code == 0, result.output
    (context,) = passed
    assert isinstance(context, ssl.SSLContext)
    assert context.verify_mode == ssl.CERT_NONE  # the pin is the check
