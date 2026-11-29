"""The Pi-hole releases script: the issue it opens for a newer release."""

import json
import runpy
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).parent.parent
SCRIPT: dict[str, Any] = runpy.run_path(str(ROOT / "scripts" / "pihole_releases.py"))
MODELED = {"core": "v6.6", "web": "v6.6.1", "ftl": "v6.9"}
SPEC = "src/api/docs/content/specs/"
type Gh = Callable[..., Any]


def file(filename: str, patch: str | None = "@@ -1 +1 @@\n-old\n+new") -> dict[str, Any]:
    changed: dict[str, Any] = {"filename": filename, "status": "modified", "additions": 1, "deletions": 1}
    if patch is not None:
        changed["patch"] = patch
    return changed


@pytest.fixture
def gh(monkeypatch: pytest.MonkeyPatch) -> Callable[[Gh], list[tuple[tuple[str, ...], str | None]]]:
    """Answer the script's `gh api` calls with a function, and record them.

    run_path returns a copy of the script's globals, so the fake goes into the
    globals its functions use.
    """

    def use(answer: Gh) -> list[tuple[tuple[str, ...], str | None]]:
        calls: list[tuple[tuple[str, ...], str | None]] = []

        def fake(*args: str, stdin: str | None = None) -> Any:
            calls.append((args, stdin))
            return answer(*args)

        monkeypatch.setitem(SCRIPT["issue"].__globals__, "_gh", fake)
        return calls

    return use


def test_no_issue_when_pihole_versions_matches_the_latest_releases() -> None:
    assert SCRIPT["issue"](MODELED, MODELED) is None


def test_the_issue_names_the_newer_releases_and_shows_ftls_api_changes(gh: Callable[[Gh], Any]) -> None:
    files = [
        file(f"{SPEC}dns.yaml"),
        file(f"{SPEC}stats.yaml", patch=None),
        file("src/api/dns.c"),
        file("src/dnsmasq/cache.c"),
    ]
    calls = gh(lambda *_: {"files": files})

    title, body = SCRIPT["issue"](MODELED, MODELED | {"ftl": "v6.10"})

    assert title == "Pi-hole released FTL v6.10"
    assert "| FTL | v6.9 | v6.10 | [changes](https://github.com/pi-hole/FTL/compare/v6.9...v6.10) |" in body
    assert "| core | v6.6 | v6.6 |  |" in body
    assert "2 spec files and 1 source files under `src/api/` changed." in body
    assert "<code>dns.yaml</code> (modified, +1 −1)</summary>\n\n```diff\n@@ -1 +1 @@\n-old\n+new\n```" in body
    assert "- <code>stats.yaml</code> (modified, +1 −1): too large for GitHub to show here." in body
    assert "- `dns.c` (modified, +1 −1)" in body
    # Only the API's files count.
    assert "cache.c" not in body
    assert calls == [(("repos/pi-hole/FTL/compare/v6.9...v6.10",), None)]


def test_without_a_new_ftl_the_issue_says_the_api_should_be_the_same(gh: Callable[[Gh], Any]) -> None:
    calls = gh(lambda *_: pytest.fail("FTL has no new release to compare"))

    title, body = SCRIPT["issue"](MODELED, MODELED | {"web": "v6.7"})

    assert title == "Pi-hole released web v6.7"
    assert "FTL, which serves the API, has no new release, so the API should be the same." in body
    assert calls == []


def test_a_body_too_long_for_github_is_cut_short(gh: Callable[[Gh], Any]) -> None:
    gh(lambda *_: {"files": [file(f"{SPEC}config.yaml", patch="+line\n" * 20_000)]})

    _, body = SCRIPT["issue"](MODELED, MODELED | {"ftl": "v6.10"})

    assert len(body) <= SCRIPT["MAX_BODY"] + 100
    assert body.endswith("…cut short: see the comparison links above for the rest.")


def test_an_issue_is_opened_once(gh: Callable[[Gh], Any], capsys: pytest.CaptureFixture[str]) -> None:
    def answer(*args: str) -> Any:
        if args[0] == "-X":
            return {"html_url": "https://github.com/owner/repo/issues/2"}
        # GitHub lists pull requests as issues: an open one with the same title
        # doesn't count.
        pull = {"title": "Pi-hole released FTL v6.10", "html_url": "https://github.com/owner/repo/pull/1"}
        return [pull | {"pull_request": {}}]

    calls = gh(answer)

    SCRIPT["open_issue"]("owner/repo", "Pi-hole released FTL v6.10", "The body.")

    [_, (args, stdin)] = calls
    assert args == ("-X", "POST", "repos/owner/repo/issues", "--input", "-")
    assert json.loads(stdin or "") == {"title": "Pi-hole released FTL v6.10", "body": "The body."}
    assert "Opened https://github.com/owner/repo/issues/2" in capsys.readouterr().out


def test_an_issue_already_open_is_not_opened_again(gh: Callable[[Gh], Any], capsys: pytest.CaptureFixture[str]) -> None:
    already = {"title": "Pi-hole released FTL v6.10", "html_url": "https://github.com/owner/repo/issues/1"}
    calls = gh(lambda *_: [already])

    SCRIPT["open_issue"]("owner/repo", "Pi-hole released FTL v6.10", "The body.")

    assert [args[0] for args, _ in calls] == ["repos/owner/repo/issues?state=open&per_page=100"]
    assert "Already open: https://github.com/owner/repo/issues/1" in capsys.readouterr().out


@pytest.mark.parametrize("pair", ["dns=v6.9", "ftl", "ftl="])
def test_modeled_takes_a_component_and_a_version(pair: str) -> None:
    with pytest.raises(SystemExit, match="--modeled takes component=version"):
        SCRIPT["_modeled"]([pair])
