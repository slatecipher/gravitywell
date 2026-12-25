"""The gravitywell-mcp package, its Claude Desktop bundle and registry entry."""

import json
import re
import runpy
import tomllib
import zipfile
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).parent.parent
SOURCE = ROOT / "mcp-package"
BUILD: dict[str, Any] = runpy.run_path(str(ROOT / "scripts" / "mcp_package.py"))
LAUNCHER: dict[str, Any] = runpy.run_path(str(SOURCE / "src" / "gravitywell_mcp" / "__init__.py"))


@pytest.mark.parametrize(
    ("environ", "extra", "expected"),
    [
        pytest.param({}, [], ["mcp"], id="the saved Pi-holes"),
        pytest.param({"PIHOLE_URL": "http://pi.hole"}, [], ["--env", "mcp"], id="the environment's"),
        pytest.param({"PIHOLE_PASSWORD": "secret"}, [], ["--env", "mcp"], id="a password alone, which is refused"),
        pytest.param({"PIHOLE_SECONDARY_URL": "http://pi-2.lan"}, [], ["--env", "mcp"], id="a secondary alone, too"),
        pytest.param({"GRAVITYWELL_ACCESS": " Write "}, [], ["mcp", "--access", "write"], id="the access"),
        pytest.param(
            {"GRAVITYWELL_ACCESS": "write"},
            ["--access", "read"],
            ["mcp", "--access", "write", "--access", "read"],
            id="an argument comes last, so it wins",
        ),
    ],
)
def test_the_environment_chooses_the_arguments(environ: dict[str, str], extra: list[str], expected: list[str]) -> None:
    assert LAUNCHER["arguments"](LAUNCHER["settings"](environ), extra) == expected


@pytest.mark.parametrize("empty", ["", " ", "${user_config.key_pin}"])
def test_a_field_left_empty_is_not_set(empty: str) -> None:
    assert LAUNCHER["settings"]({"PIHOLE_KEY_PIN": empty}) == {}


def test_an_empty_password_is_kept_but_names_no_pi_hole_alone() -> None:
    given = LAUNCHER["settings"]({"PIHOLE_PASSWORD": "", "PIHOLE_SECONDARY_PASSWORD": "${user_config.x}"})
    assert given == {"PIHOLE_PASSWORD": ""}
    assert LAUNCHER["arguments"](given, []) == ["mcp"]


@pytest.mark.parametrize(
    ("typed", "url"),
    [
        ("pi.hole", "http://pi.hole"),
        ("http://pi.hole/admin/", "http://pi.hole"),
        ("https://192.168.1.2:8443", "https://192.168.1.2:8443"),
    ],
)
def test_the_url_may_be_what_a_browser_shows(typed: str, url: str) -> None:
    given = {"PIHOLE_URL": typed, "PIHOLE_SECONDARY_URL": typed}
    assert LAUNCHER["settings"](given) == dict.fromkeys(given, url)


def test_the_bundle_names_its_files_and_the_settings_the_launcher_reads(tmp_path: Path) -> None:
    path = tmp_path / "test.mcpb"
    BUILD["write_bundle"](path, "1.2.3")
    with zipfile.ZipFile(path) as bundle:
        manifest = json.loads(bundle.read("manifest.json"))
        project = tomllib.loads(bundle.read("pyproject.toml").decode())
        assert manifest["server"]["entry_point"] in bundle.namelist()
    assert manifest["version"] == "1.2.3"
    assert project["project"]["dependencies"] == ["gravitywell[mcp]==1.2.3"]
    env = manifest["server"]["mcp_config"]["env"]
    assert set(env) <= set(LAUNCHER["_SETTINGS"])
    assert set(env.values()) == {f"${{user_config.{name}}}" for name in manifest["user_config"]}


def test_the_registry_entry_matches_the_package() -> None:
    entry = json.loads(BUILD["registry_entry"]("1.2.3", b"bundle"))
    package, bundle = entry["packages"]
    # The registry's limit.
    assert len(entry["description"]) <= 100
    assert entry["version"] == package["version"] == "1.2.3"
    assert "/v1.2.3/" in bundle["identifier"]
    assert bundle["fileSha256"] != "0" * 64
    assert {variable["name"] for variable in package["environmentVariables"]} <= set(LAUNCHER["_SETTINGS"])
    # How the registry checks who owns the PyPI package.
    marker = re.search(r"<!-- mcp-name: (\S+) -->", (SOURCE / "README.md").read_text())
    assert marker is not None
    assert marker[1] == entry["name"]
