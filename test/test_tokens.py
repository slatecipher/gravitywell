import stat
from pathlib import Path

import pytest

from gravitywell._tokens import hash_token, new_token, save_tokens
from gravitywell.config import TokenConfig, load_tokens

SHA256 = "a" * 64
OTHER_SHA256 = "b" * 64


def test_save_writes_tokens_load_tokens_reads_back(config_dir: Path) -> None:
    tokens = [TokenConfig("alice", SHA256, "destructive"), TokenConfig("guest-1", OTHER_SHA256, "read", ("stats",))]

    save_tokens(tokens)

    assert load_tokens() == tokens


def test_save_writes_a_file_only_its_owner_can_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    directory = tmp_path / "config" / "gravitywell"

    save_tokens([TokenConfig("alice", SHA256, "read")])

    modes = {path.name: stat.S_IMODE(path.stat().st_mode) for path in [directory, *directory.iterdir()]}
    assert modes == {"gravitywell": 0o700, "tokens.toml": 0o600}


def test_no_tokens_saved_is_an_empty_list_unlike_no_file(config_dir: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_tokens()

    save_tokens([])

    assert load_tokens() == []


@pytest.mark.parametrize(
    ("toml", "message"),
    [
        pytest.param("[alice", "isn't valid TOML", id="not TOML"),
        pytest.param(f'["al ice"]\nsha256 = "{SHA256}"\naccess = "read"\n', "isn't a token's name", id="name"),
        pytest.param('alice = "read"\n', "must be a section, [alice]", id="not a section"),
        pytest.param(f'[alice]\nsha256 = "{SHA256}"\naccess = "read"\nacess = 1\n', "unknown keys: acess", id="key"),
        pytest.param('[alice]\nsha256 = "ABC"\naccess = "read"\n', "sha256 in [alice]", id="hash"),
        pytest.param(f'[alice]\nsha256 = "{SHA256}"\naccess = "admin"\n', "access in [alice]", id="access"),
        pytest.param(f'[alice]\nsha256 = "{SHA256}"\naccess = "read"\nareas = []\n', "areas in [alice]", id="areas"),
        pytest.param(
            f'[alice]\nsha256 = "{SHA256}"\naccess = "read"\n[bob]\nsha256 = "{SHA256}"\naccess = "read"\n',
            "[bob] and [alice]",
            id="the same token twice",
        ),
    ],
)
def test_load_tokens_refuses_a_wrong_file_naming_it(config_dir: Path, toml: str, message: str) -> None:
    (config_dir / "tokens.toml").write_text(toml, encoding="utf-8")

    with pytest.raises(ValueError, match="tokens.toml") as raised:
        load_tokens()

    assert message in str(raised.value)


def test_a_new_token_is_long_random_and_marked() -> None:
    tokens = {new_token() for _ in range(100)}

    assert len(tokens) == 100
    assert all(token.startswith("gw_") and len(token) == 46 for token in tokens)


def test_a_token_s_hash_is_its_sha_256_in_hex() -> None:
    assert hash_token("abc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"


def test_the_repr_of_a_token_leaves_out_its_hash() -> None:
    assert SHA256 not in repr(TokenConfig("alice", SHA256, "read"))
