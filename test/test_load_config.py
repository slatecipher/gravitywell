import shutil
import ssl
from collections.abc import Callable
from pathlib import Path

import pytest

from gravitywell.config import PiHoleConfig, PiHoleConfigs, load_config, load_configs

# A self-signed CA made for these tests, whose key was thrown away:
#
#     openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes \
#       -keyout /dev/null -subj "/CN=gravitywell test CA" -days 36500 \
#       -addext "keyUsage=critical,keyCertSign,cRLSign" -out test/data/ca.pem
CA_FILE = Path(__file__).parent / "data" / "ca.pem"
CA_SUBJECT = ((("commonName", "gravitywell test CA"),),)

PRIMARY = '[primary]\nurl = "http://primary.lan"\nverify = true\n'
SECONDARY = '[secondary]\nurl = "https://secondary.lan"\nverify = false\n'
# conftest.py's `write_config` fixture.
type WriteConfig = Callable[..., None]


def test_load_config_loads_the_primary_by_default(write_config: WriteConfig) -> None:
    write_config(PRIMARY + SECONDARY, primary="primary-password", secondary="secondary-password")

    assert load_config() == PiHoleConfig("http://primary.lan", "primary-password", True)


def test_load_config_loads_the_secondary(write_config: WriteConfig) -> None:
    write_config(PRIMARY + SECONDARY, primary="primary-password", secondary="secondary-password")

    assert load_config("secondary") == PiHoleConfig("https://secondary.lan", "secondary-password", False)


def test_load_config_ignores_the_environment(write_config: WriteConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    write_config(PRIMARY, primary="primary-password")
    monkeypatch.setenv("PIHOLE_URL", "http://other.lan")
    monkeypatch.setenv("PIHOLE_PASSWORD", "other-password")

    assert load_config() == PiHoleConfig("http://primary.lan", "primary-password", True)


def test_load_config_reads_the_password_as_written(config_dir: Path, write_config: WriteConfig) -> None:
    write_config(PRIMARY)
    # Double quotes, in which python-dotenv would expand ${HOME} if asked to.
    (config_dir / "primary.env").write_text('PIHOLE_PASSWORD="pass $word ${HOME}"\n', encoding="utf-8")

    assert load_config().password == "pass $word ${HOME}"


def test_load_config_reads_an_empty_password(write_config: WriteConfig) -> None:
    # For a Pi-hole that has no password.
    write_config(PRIMARY, primary="")

    assert load_config().password == ""


def test_the_repr_leaves_out_the_password(write_config: WriteConfig) -> None:
    write_config(PRIMARY, primary="primary-password")

    assert "primary-password" not in repr(load_config())


@pytest.mark.parametrize("xdg_config_home", [None, "", "relative/config"], ids=["unset", "empty", "relative"])
def test_load_config_looks_in_dot_config_without_an_absolute_xdg_config_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, xdg_config_home: str | None
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    # So a relative XDG_CONFIG_HOME would be looked for in tmp_path, in vain.
    monkeypatch.chdir(tmp_path)
    if xdg_config_home is None:
        monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    else:
        monkeypatch.setenv("XDG_CONFIG_HOME", xdg_config_home)
    directory = tmp_path / ".config" / "gravitywell"
    directory.mkdir(parents=True)
    (directory / "config.toml").write_text(PRIMARY, encoding="utf-8")
    (directory / "primary.env").write_text("PIHOLE_PASSWORD=primary-password\n", encoding="utf-8")

    assert load_config().url == "http://primary.lan"


@pytest.mark.parametrize(
    ("written", "location"),
    [
        ("certs/ca.pem", "config/gravitywell/certs/ca.pem"),
        ("{tmp_path}/elsewhere/ca.pem", "elsewhere/ca.pem"),
        ("~/ca.pem", "home/ca.pem"),
    ],
    ids=["relative to the folder", "absolute", "in the home folder"],
)
def test_load_config_trusts_the_ca_file_saved(
    write_config: WriteConfig, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, written: str, location: str
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    # So a relative path read against the working directory isn't found.
    monkeypatch.chdir(tmp_path)
    ca_file = tmp_path / location
    ca_file.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(CA_FILE, ca_file)
    verify = written.format(tmp_path=tmp_path.as_posix())
    write_config(f'[primary]\nurl = "https://pi.hole"\nverify = "{verify}"\n', primary="primary-password")

    context = load_config().verify

    assert isinstance(context, ssl.SSLContext)
    assert [cert["subject"] for cert in context.get_ca_certs()] == [CA_SUBJECT]


@pytest.mark.parametrize("missing", ["config.toml", "primary.env", "ca.pem"])
def test_load_config_names_a_missing_file(config_dir: Path, write_config: WriteConfig, missing: str) -> None:
    write_config('[primary]\nurl = "https://pi.hole"\nverify = "ca.pem"\n', primary="primary-password")
    shutil.copy(CA_FILE, config_dir / "ca.pem")
    (config_dir / missing).unlink()

    with pytest.raises(FileNotFoundError) as error:
        load_config()

    assert error.value.filename == str(config_dir / missing)


@pytest.mark.parametrize(
    ("config", "env", "message"),
    [
        pytest.param("[primary\n", None, "isn't valid TOML", id="invalid TOML"),
        pytest.param(SECONDARY, None, r"has no \[primary\] Pi-hole", id="no section"),
        pytest.param('primary = "http://pi.hole"\n', None, r"has no \[primary\] Pi-hole", id="not a section"),
        pytest.param("[primary]\nverify = true\n", None, r"url in \[primary\]", id="no url"),
        pytest.param("[primary]\nurl = 42\nverify = true\n", None, r"url in \[primary\]", id="url not text"),
        pytest.param('[primary]\nurl = "pi.hole"\nverify = true\n', None, r"url in \[primary\]", id="url no scheme"),
        pytest.param('[primary]\nurl = "ftp://pi.hole"\nverify = true\n', None, r"url in \[primary\]", id="url ftp"),
        pytest.param('[primary]\nurl = "http://"\nverify = true\n', None, r"url in \[primary\]", id="url no host"),
        pytest.param(
            '[primary]\nurl = "http://pi.hole:abc"\nverify = true\n', None, r"url in \[primary\]", id="url bad port"
        ),
        pytest.param(
            '[primary]\nurl = "http://pi.hole"\nverity = false\n',
            None,
            r"verify in \[primary\]",
            id="verify misspelled",
        ),
        pytest.param('[primary]\nurl = "http://pi.hole"\nverify = 1\n', None, r"verify in \[primary\]", id="verify 1"),
        pytest.param(
            '[primary]\nurl = "http://pi.hole"\nverify = ""\n', None, r"verify in \[primary\]", id="verify empty"
        ),
        pytest.param(
            '[primary]\nurl = "https://pi.hole"\nverify = "config.toml"\n',
            None,
            "Can't load the CA file",
            id="verify not a certificate",
        ),
        pytest.param(PRIMARY, "OTHER=value\n", "doesn't set PIHOLE_PASSWORD", id="no password"),
        pytest.param(PRIMARY, "PIHOLE_PASSWORD\n", "doesn't set PIHOLE_PASSWORD", id="password no value"),
    ],
)
def test_load_config_refuses_a_wrong_value(
    config_dir: Path, write_config: WriteConfig, config: str, env: str | None, message: str
) -> None:
    write_config(config, primary="primary-password")
    if env is not None:
        (config_dir / "primary.env").write_text(env, encoding="utf-8")

    with pytest.raises(ValueError, match=message) as error:
        load_config()

    # Each message names the file to fix.
    assert str(config_dir) in str(error.value)


def test_load_configs_loads_both(write_config: WriteConfig) -> None:
    write_config(PRIMARY + SECONDARY, primary="primary-password", secondary="secondary-password")

    assert load_configs() == PiHoleConfigs(
        PiHoleConfig("http://primary.lan", "primary-password", True),
        PiHoleConfig("https://secondary.lan", "secondary-password", False),
    )


def test_load_configs_has_no_secondary_without_a_section(write_config: WriteConfig) -> None:
    write_config(PRIMARY, primary="primary-password")

    assert load_configs().secondary is None


@pytest.mark.parametrize(
    ("config", "urls"),
    [
        pytest.param(PRIMARY + SECONDARY, ["http://primary.lan", "https://secondary.lan"], id="both"),
        pytest.param(PRIMARY, ["http://primary.lan"], id="no secondary"),
    ],
)
def test_iterating_over_the_configs_yields_each_saved_pi_hole(
    write_config: WriteConfig, config: str, urls: list[str]
) -> None:
    write_config(config, primary="primary-password", secondary="secondary-password")

    assert [pi_hole.url for pi_hole in load_configs()] == urls


def test_load_configs_needs_a_primary(write_config: WriteConfig) -> None:
    write_config(SECONDARY, secondary="secondary-password")

    with pytest.raises(ValueError, match=r"has no \[primary\] Pi-hole"):
        load_configs()


@pytest.mark.parametrize(
    ("config", "error"),
    [
        pytest.param(PRIMARY + '[secondary]\nurl = "pi-2.lan"\nverify = true\n', ValueError, id="wrong value"),
        pytest.param(PRIMARY + SECONDARY, FileNotFoundError, id="no password file"),
    ],
)
def test_load_configs_refuses_a_broken_secondary(
    write_config: WriteConfig, config: str, error: type[Exception]
) -> None:
    write_config(config, primary="primary-password")

    with pytest.raises(error):
        load_configs()
