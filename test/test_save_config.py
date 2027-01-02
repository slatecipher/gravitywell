import shutil
import ssl
import stat
from pathlib import Path

import pytest

from gravitywell._config import KeyPin, SavedPiHole, save_config
from gravitywell.config import PiHoleConfig, load_config

CA_FILE = Path(__file__).parent / "data" / "ca.pem"
PRIMARY = SavedPiHole("primary", "http://primary.lan", "primary-password", True)


@pytest.mark.parametrize(
    "password",
    ["it's", "back\\slash\\", "$HOME ${HOME}", "#hash", "  spaces  ", "pässwörd 🔒", "del\x7f", "line\nbreak", ""],
    ids=["quote", "backslash", "dollar", "hash", "spaces", "non-ASCII", "DEL", "newline", "empty"],
)
def test_save_writes_a_password_load_config_reads_back(config_dir: Path, password: str) -> None:
    save_config([SavedPiHole("primary", "http://pi.hole", password, True)])

    assert load_config()["primary"] == PiHoleConfig("primary", "http://pi.hole", password, True)


def test_save_writes_each_pi_hole(config_dir: Path) -> None:
    save_config([PRIMARY, SavedPiHole("secondary", "https://pi.hole", "secondary", False)])

    assert load_config()["secondary"] == PiHoleConfig("secondary", "https://pi.hole", "secondary", False)


def test_save_writes_a_ca_file_load_config_trusts(config_dir: Path, tmp_path: Path) -> None:
    # TOML needs the quotes and the backslash escaped.
    ca_file = tmp_path / 'my "certs" ü \\ x' / "ca.pem"
    ca_file.parent.mkdir()
    shutil.copy(CA_FILE, ca_file)

    save_config([SavedPiHole("primary", "https://pi.hole", "primary-password", ca_file)])

    context = load_config()["primary"].verify
    assert not isinstance(context, bool)
    assert [cert["subject"] for cert in context.get_ca_certs()] == [((("commonName", "gravitywell test CA"),),)]


def test_save_writes_files_only_their_owner_can_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    directory = tmp_path / "config" / "gravitywell"
    pi_hole = SavedPiHole("primary", "http://pi.hole", "primary-password", True)

    save_config([pi_hole])
    # Saving again replaces a file others could read with one they can't.
    (directory / "credentials.toml").chmod(0o644)
    save_config([pi_hole])

    modes = {path.name: stat.S_IMODE(path.stat().st_mode) for path in [directory, *directory.iterdir()]}
    assert modes == {"gravitywell": 0o700, "config.toml": 0o600, "credentials.toml": 0o600}


def test_save_without_a_pi_hole_removes_its_password(config_dir: Path) -> None:
    save_config([PRIMARY, SavedPiHole("secondary", "http://pi.hole", "secondary", True)])

    save_config([PRIMARY])

    assert "secondary" not in (config_dir / "credentials.toml").read_text(encoding="utf-8")
    assert "secondary" not in load_config()


def test_a_failed_save_leaves_the_saved_files_as_they_were(config_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    save_config([SavedPiHole("primary", "http://pi.hole", "old-password", True)])

    def fail(*_: object) -> None:
        raise OSError("disk full")

    # Only for this save: undoing every patch would undo config_dir's too.
    with monkeypatch.context() as patch, pytest.raises(OSError, match="disk full"):
        patch.setattr("gravitywell._config.os.replace", fail)
        save_config([SavedPiHole("primary", "http://pi.hole", "new-password", True)])

    assert load_config()["primary"].password == "old-password"
    assert sorted(path.name for path in config_dir.iterdir()) == ["config.toml", "credentials.toml"]


def test_the_repr_of_a_pi_hole_to_save_leaves_out_the_password() -> None:
    assert "primary-password" not in repr(SavedPiHole("primary", "http://pi.hole", "primary-password", True))


def test_save_writes_in_the_folder_given(tmp_path: Path) -> None:
    directory = tmp_path / "elsewhere"

    save_config([SavedPiHole("primary", "http://pi.hole", "elsewhere", True)], directory=directory)

    assert load_config(directory=directory)["primary"] == PiHoleConfig("primary", "http://pi.hole", "elsewhere", True)


def test_save_writes_a_key_pin_in_place_of_verify(config_dir: Path) -> None:
    pin = "e2TX6BOtt4lpKg72nUFCeZ03r6FZiZGM4rzTTKDlwFI="

    save_config([SavedPiHole("primary", "https://192.168.1.2", "primary-password", KeyPin(pin))])

    config = (config_dir / "config.toml").read_text()
    assert f'key_pin = "{pin}"' in config
    assert "verify" not in config
    assert isinstance(load_config()["primary"].verify, ssl.SSLContext)
