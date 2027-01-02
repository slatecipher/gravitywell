import os
import ssl
from collections.abc import Callable
from pathlib import Path

import pytest

from gravitywell.config import PiHoleConfig, PiHoleConfigs, load_env

NAMES = [f"PIHOLE_{which}{name}" for which in ("", "SECONDARY_") for name in ("URL", "PASSWORD", "KEY_PIN", "VERIFY")]
PIN = "e2TX6BOtt4lpKg72nUFCeZ03r6FZiZGM4rzTTKDlwFI="
PRIMARY = PiHoleConfig("primary", "http://env.lan", "env-password", True)
# conftest.py's `write_config` fixture.
type WriteConfig = Callable[..., None]


@pytest.fixture(autouse=True)
def environment(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in NAMES:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PIHOLE_URL", PRIMARY.url)
    monkeypatch.setenv("PIHOLE_PASSWORD", PRIMARY.password)


def test_load_env_ignores_the_saved_files(write_config: WriteConfig) -> None:
    write_config(
        '[primary]\nurl = "http://saved.lan"\nverify = true\n[secondary]\nurl = "http://saved-2.lan"\nverify = true\n',
        primary="saved",
        secondary="saved",
    )

    assert load_env() == PiHoleConfigs((PRIMARY,))


def test_load_env_loads_a_secondary(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PIHOLE_SECONDARY_URL", "https://env-2.lan")
    monkeypatch.setenv("PIHOLE_SECONDARY_PASSWORD", "env-password-2")
    monkeypatch.setenv("PIHOLE_SECONDARY_VERIFY", "false")

    assert list(load_env()) == [PRIMARY, PiHoleConfig("secondary", "https://env-2.lan", "env-password-2", False)]


def test_load_env_raises_for_a_missing_ca_file_as_load_config_does(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PIHOLE_VERIFY", "/no/such/ca.pem")

    with pytest.raises(FileNotFoundError, match="PIHOLE_VERIFY") as raised:
        load_env()
    assert raised.value.filename == "/no/such/ca.pem"


def test_an_empty_variable_counts_as_not_set(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for name in NAMES:
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("PIHOLE_KEY_PIN", PIN)  # and PIHOLE_VERIFY is empty, so there's no conflict
    env_file = tmp_path / "pi.env"
    env_file.write_text("PIHOLE_URL=http://file.lan\n", encoding="utf-8")

    configs = load_env(env_file=env_file)

    assert configs["primary"].url == "http://file.lan"
    assert isinstance(configs["primary"].verify, ssl.SSLContext)
    assert "secondary" not in configs


def test_an_empty_password_is_for_a_pi_hole_without_one(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PIHOLE_PASSWORD", "")
    monkeypatch.setenv("PIHOLE_KEY_PIN", "")

    assert load_env()["primary"] == PiHoleConfig("primary", PRIMARY.url, "", True)


@pytest.mark.parametrize("kind", [str, Path])
def test_load_env_reads_a_file_and_leaves_the_environment(
    kind: type[str | Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("PIHOLE_PASSWORD")
    env_file = tmp_path / "pi.env"
    env_file.write_text("PIHOLE_URL=http://file.lan\nPIHOLE_PASSWORD='pa$$ ${HOME}'\n", encoding="utf-8")

    assert load_env(env_file=kind(env_file))["primary"] == PiHoleConfig("primary", PRIMARY.url, "pa$$ ${HOME}", True)
    assert "PIHOLE_PASSWORD" not in os.environ


def test_load_env_raises_for_a_missing_file(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_env(env_file=tmp_path / "missing.env")
