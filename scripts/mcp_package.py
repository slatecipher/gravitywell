"""Build what makes the MCP server easy to install, into `dist-mcp/`.

From the sources in `mcp-package/`, with gravitywell's version in place of
each `0.0.0`:

- `gravitywell_mcp-X.Y.Z*`: the `gravitywell-mcp` package, for PyPI.
- `gravitywell-mcp.mcpb`: the one-click bundle for Claude Desktop.
- `server.json`: the MCP Registry's entry, with the bundle's hash.

    uv run python scripts/mcp_package.py

It publishes nothing: the Release workflow does.
"""

import hashlib
import json
import shutil
import subprocess  # noqa: S404 - runs uv, see build
import tempfile
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).parent.parent
SOURCE = ROOT / "mcp-package"
OUTPUT = ROOT / "dist-mcp"
BUNDLE = "gravitywell-mcp.mcpb"
PLACEHOLDER = "0.0.0"
NO_HASH = "0" * 64


def project_version() -> str:
    """Return gravitywell's version, from `pyproject.toml`."""
    return str(tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"])


def stamped(path: Path, version: str) -> str:
    """Return a source file's text with `version` for each placeholder."""
    return path.read_text(encoding="utf-8").replace(PLACEHOLDER, version)


def bundle_files(version: str) -> dict[str, str]:
    """Return the bundle's files: each one's path in it, and its text."""
    return {
        "manifest.json": stamped(SOURCE / "bundle" / "manifest.json", version),
        "pyproject.toml": stamped(SOURCE / "bundle" / "pyproject.toml", version),
        "server/main.py": (SOURCE / "src" / "gravitywell_mcp" / "__init__.py").read_text(encoding="utf-8"),
        "LICENSE": (ROOT / "LICENSE").read_text(encoding="utf-8"),
    }


def write_bundle(path: Path, version: str) -> None:
    """Write the bundle, a zip file, the same bytes for the same sources."""
    with zipfile.ZipFile(path, "w") as bundle:
        for name, text in bundle_files(version).items():
            # A ZipInfo's own date is fixed, unlike a file's.
            entry = zipfile.ZipInfo(name)
            entry.compress_type = zipfile.ZIP_DEFLATED
            entry.external_attr = 0o644 << 16
            bundle.writestr(entry, text)


def registry_entry(version: str, bundle: bytes) -> str:
    """Return `server.json` for a version, with its bundle's hash."""
    text = stamped(SOURCE / "server.json", version).replace(NO_HASH, hashlib.sha256(bundle).hexdigest())
    json.loads(text)
    return text


def build(output: Path = OUTPUT) -> None:
    """Build everything into `output`, replacing what's there."""
    version = project_version()
    shutil.rmtree(output, ignore_errors=True)
    output.mkdir()
    with tempfile.TemporaryDirectory() as folder:
        package = Path(folder) / "gravitywell-mcp"
        shutil.copytree(SOURCE / "src", package / "src", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy(SOURCE / "README.md", package)
        shutil.copy(ROOT / "LICENSE", package)
        (package / "pyproject.toml").write_text(stamped(SOURCE / "pyproject.toml", version), encoding="utf-8")
        subprocess.run(["uv", "build", "--out-dir", str(output.resolve()), str(package)], check=True)  # noqa: S603, S607
    write_bundle(output / BUNDLE, version)
    entry = registry_entry(version, (output / BUNDLE).read_bytes())
    (output / "server.json").write_text(entry, encoding="utf-8")


if __name__ == "__main__":
    build()
