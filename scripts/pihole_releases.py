"""Check Pi-hole's latest releases against `gravitywell.PIHOLE_VERSIONS`.

When a component has a newer release, it opens an issue that names the new
versions and shows how FTL's API changed between the release gravitywell was
modeled on and the new one: the diff of its OpenAPI spec, and the source files
under `src/api/` that changed, since FTL can send what its spec doesn't say.
The `Pi-hole releases` workflow runs it each week. It needs the `gh` CLI,
logged in, or `GH_TOKEN` set.

    uv run scripts/pihole_releases.py --dry-run
    uv run scripts/pihole_releases.py --dry-run --modeled ftl=v6.8

`--dry-run` prints the issue rather than opening it, and `--modeled` pretends
gravitywell was modeled on another release, to preview an issue.
"""

import argparse
import json
import os
import subprocess  # noqa: S404 - runs gh, see _gh
import sys
from collections.abc import Mapping
from typing import Any, Literal, cast

from gravitywell import PIHOLE_VERSIONS

type Component = Literal["core", "web", "ftl"]

REPOS: Mapping[Component, str] = {"core": "pi-hole/pi-hole", "web": "pi-hole/web", "ftl": "pi-hole/FTL"}
NAMES: Mapping[Component, str] = {"core": "core", "web": "web", "ftl": "FTL"}
API_PATH = "src/api/"
SPEC_PATH = "src/api/docs/content/specs/"
# GitHub refuses an issue body over 65,536 characters; this leaves room for the
# note that the diff was cut short.
MAX_BODY = 60_000
# GitHub's comparison lists at most this many files.
MAX_FILES = 300


def _gh(*args: str, stdin: str | None = None) -> Any:
    """Call `gh api`, and return its JSON answer."""
    result = subprocess.run(["gh", "api", *args], input=stdin, capture_output=True, text=True, check=False)  # noqa: S603, S607
    if result.returncode != 0:
        sys.exit(f"gh api {args[0]} failed: {result.stderr.strip()}")
    return json.loads(result.stdout)


def latest_releases() -> dict[Component, str]:
    """Return the tag of each component's latest release."""
    return {component: str(_gh(f"repos/{repo}/releases/latest")["tag_name"]) for component, repo in REPOS.items()}


def compare_url(component: Component, old: str, new: str) -> str:
    """Return the GitHub page that compares two of a component's tags."""
    return f"https://github.com/{REPOS[component]}/compare/{old}...{new}"


def _counts(file: Mapping[str, Any]) -> str:
    return f"{file['status']}, +{file['additions']} −{file['deletions']}"


def api_changes(old: str, new: str) -> str:
    """Describe in Markdown how FTL's API changed between two of its tags."""
    comparison = cast("dict[str, Any]", _gh(f"repos/{REPOS['ftl']}/compare/{old}...{new}"))
    files = cast("list[dict[str, Any]]", comparison.get("files", []))
    changed = [file for file in files if str(file["filename"]).startswith(API_PATH)]
    specs = [file for file in changed if str(file["filename"]).startswith(SPEC_PATH)]
    sources = [file for file in changed if not str(file["filename"]).startswith(SPEC_PATH)]
    if not changed:
        return f"Nothing under `{API_PATH}` changed between FTL {old} and {new}, so the API should be the same."

    lines = [f"{len(specs)} spec files and {len(sources)} source files under `{API_PATH}` changed."]
    if len(files) >= MAX_FILES:
        full = compare_url("ftl", old, new)
        lines.append(f"GitHub lists only the first {MAX_FILES} changed files: see the [full comparison]({full}).")
    if specs:
        lines += ["", "### Spec", ""]
        for file in specs:
            summary = f"<code>{str(file['filename']).removeprefix(SPEC_PATH)}</code> ({_counts(file)})"
            patch = file.get("patch")
            if patch is None:
                lines.append(f"- {summary}: too large for GitHub to show here.")
            else:
                lines += [f"<details><summary>{summary}</summary>", "", "```diff", str(patch), "```", "", "</details>"]
    if sources:
        lines += ["", "### Source", ""]
        lines += [f"- `{str(file['filename']).removeprefix(API_PATH)}` ({_counts(file)})" for file in sources]
    return "\n".join(lines)


def issue(modeled: Mapping[Component, str], latest: Mapping[Component, str]) -> tuple[str, str] | None:
    """Return the issue's title and body, or `None` if no release is newer."""
    newer: list[Component] = [component for component in REPOS if latest[component] != modeled[component]]
    if not newer:
        return None
    title = "Pi-hole released " + ", ".join(f"{NAMES[component]} {latest[component]}" for component in newer)
    rows = [
        f"| {NAMES[component]} | {modeled[component]} | {latest[component]} | "
        + (f"[changes]({compare_url(component, modeled[component], latest[component])})" if component in newer else "")
        + " |"
        for component in REPOS
    ]
    parts = [
        "gravitywell was modeled on, and tested against, the releases in `PIHOLE_VERSIONS`. "
        "Pi-hole has released newer ones:",
        "",
        "| Component | Modeled on | Latest | |",
        "|---|---|---|---|",
        *rows,
        "",
        "## FTL's API",
        "",
        api_changes(modeled["ftl"], latest["ftl"])
        if "ftl" in newer
        else "FTL, which serves the API, has no new release, so the API should be the same.",
        "",
        "## What to do",
        "",
        "Check each change against gravitywell's endpoints and models, and against what FTL sends, as "
        "CLAUDE.md's Pi-hole section says. Then update `PIHOLE_VERSIONS` (`src/gravitywell/_version.py`) "
        "and the docs that quote it.",
    ]
    body = "\n".join(parts)
    if len(body) > MAX_BODY:
        body = body[:MAX_BODY] + "\n\n…cut short: see the comparison links above for the rest."
    return title, body


def open_issue(repository: str, title: str, body: str) -> None:
    """Open the issue, unless an open one has the same title already."""
    for item in cast("list[dict[str, Any]]", _gh(f"repos/{repository}/issues?state=open&per_page=100")):
        if item.get("title") == title and "pull_request" not in item:
            print(f"Already open: {item['html_url']}")
            return
    created = _gh(
        "-X", "POST", f"repos/{repository}/issues", "--input", "-", stdin=json.dumps({"title": title, "body": body})
    )
    print(f"Opened {created['html_url']}")


def _modeled(pairs: list[str]) -> dict[Component, str]:
    versions: dict[Component, str] = dict(PIHOLE_VERSIONS)
    for pair in pairs:
        component, _, version = pair.partition("=")
        if component not in REPOS or not version:
            sys.exit(f"--modeled takes component=version, with core, web or ftl, not {pair!r}.")
        versions[cast("Component", component)] = version
    return versions


def main() -> None:
    """Open an issue if Pi-hole has a release newer than `PIHOLE_VERSIONS`."""
    parser = argparse.ArgumentParser(
        description="Open an issue when Pi-hole releases something newer than PIHOLE_VERSIONS."
    )
    parser.add_argument("--dry-run", action="store_true", help="Print the issue rather than open it.")
    parser.add_argument(
        "--modeled",
        action="append",
        default=[],
        metavar="COMPONENT=VERSION",
        help="Pretend gravitywell was modeled on another release, such as ftl=v6.8.",
    )
    parser.add_argument(
        "--repo",
        default=os.environ.get("GITHUB_REPOSITORY", "slatecipher/gravitywell"),
        help="The repository to open the issue in.",
    )
    args = parser.parse_args()

    found = issue(_modeled(args.modeled), latest_releases())
    if found is None:
        print("PIHOLE_VERSIONS matches Pi-hole's latest releases.")
        return
    title, body = found
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as file:
            file.write(f"# {title}\n\n{body}\n")
    if args.dry_run:
        print(f"{title}\n\n{body}")
    else:
        open_issue(args.repo, title, body)


if __name__ == "__main__":
    main()
