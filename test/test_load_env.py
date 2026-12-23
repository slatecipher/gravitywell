import os
from collections.abc import Callable
from pathlib import Path

import pytest

from gravitywell.config import PiHoleConfig, PiHoleConfigs, load_env

NAMES = [f"PIHOLE_{which}{name}" for which in ("", "SECONDARY_") for name in ("URL", "PASSWORD", "KEY_PIN", "VERIFY")]
PRIMARY = PiHoleConfig("http://env.lan", "env-password", True)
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

    assert load_env() == PiHoleConfigs(PRIMARY, None)


def test_load_env_loads_a_secondary(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PIHOLE_SECONDARY_URL", "https://env-2.lan")
    monkeypatch.setenv("PIHOLE_SECONDARY_PASSWORD", "env-password-2")
    monkeypatch.setenv("PIHOLE_SECONDARY_VERIFY", "false")

    assert list(load_env()) == [PRIMARY, PiHoleConfig("https://env-2.lan", "env-password-2", False)]


def test_load_env_raises_a_value_error_that_names_the_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PIHOLE_VERIFY", "/no/such/ca.pem")

    with pytest.raises(ValueError, match="PIHOLE_VERIFY: can't read /no/such/ca.pem"):
        load_env()


@pytest.mark.parametrize("kind", [str, Path])
def test_load_env_reads_a_file_and_leaves_the_environment(
    kind: type[str | Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("PIHOLE_PASSWORD")
    env_file = tmp_path / "pi.env"
    env_file.write_text("PIHOLE_URL=http://file.lan\nPIHOLE_PASSWORD='pa$$ ${HOME}'\n", encoding="utf-8")

    assert load_env(env_file=kind(env_file)).primary == PiHoleConfig(PRIMARY.url, "pa$$ ${HOME}", True)
    assert "PIHOLE_PASSWORD" not in os.environ


def test_load_env_raises_for_a_missing_file(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_env(env_file=tmp_path / "missing.env")
