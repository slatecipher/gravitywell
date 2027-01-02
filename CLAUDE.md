# CLAUDE.md

## Project

gravitywell is a third-party, typed Python client for the Pi-hole v6 REST API, built on [ClientX](https://github.com/slatecipher/ClientX). Python 3.12+. Pre-1.0. It supports Pi-hole v6 only, with sync (`PiHole`) and async (`AsyncPiHole`) clients that ship together.

### The v7 branch

`feat/pihole-v7` is a long-term branch for Pi-hole v7, which is in beta. All v7 work stays on it until v7 is stable, and `mainline` stays on Pi-hole v6. Once merged, gravitywell will support v7 only.

- Don't add v6 fallbacks or version checks here. A fix v6 needs too goes to `mainline`, which is merged into this branch.
- Pull requests for v7 go into `feat/pihole-v7`.
- Don't say gravitywell supports v7 until it does: the README, `docs/`, `llms.txt` and the package descriptions keep saying v6 until v7 is stable and the branch is ready to merge.
- Until Pi-hole tags v7, read FTL's API from its `release/v7.0` branch, and leave `PIHOLE_VERSIONS` at the last v6 release.
- Pi-hole v7 has an MCP server and clustering of its own. Don't wrap `/api/mcp` or `/api/auth/mcp`, or extend `replicate` for v7.

## Commands

```bash
uv sync --all-groups --reinstall-package gravitywell   # install; rerun after changing pyproject.toml (the version comes from metadata)
make check            # lint + typecheck + test
make lint             # ruff format + ruff check --fix on src, test, docs_src and scripts, then make docs
make typecheck        # pyright, strict on src, docs_src and scripts; gates CI
make typecheck-tests  # pyright on test/, standard mode; advisory in CI
make docs             # copy the samples into the pages, fill the reference from the docstrings, write llms-full.txt
make test-ci          # pytest with the 95% coverage gate CI uses (make test: without the gate)
make mcp-package      # build gravitywell-mcp, the Claude Desktop bundle and server.json into dist-mcp/
make release-pr       # maintainer: open the release PR and its draft release (CONTRIBUTING.md's Releasing)
uv run pytest test/test_public_api.py::test_name --no-cov   # one test, without coverage
```

- Pyright's strict mode wants explicit types on empty containers.

## Architecture

Each module's docstring holds its rules:

| Module | Its rules |
|---|---|
| `_client.py` | The clients: the `/api` path, the arguments they take, closing |
| `_auth.py` | `PiHoleAuth`: one session per client, sent in a header, logging out |
| `_resources/` | One module per API area, with its sync `Resource` and `AsyncResource` side by side |
| `_resources/insights.py` | The tools that answer in one call, and how sync and async share them |
| `_resources/config.py` | The settings allowlist, and the typed list settings |
| `_resources/logs.py` | Redacting session IDs from logs |
| `models/` | One private module per area, all re-exported from `gravitywell.models` |
| `_replicate.py` | Copying a primary onto a secondary, and what the secondary keeps |
| `_pair.py` | The tools that use both Pi-holes, on a `PiHolePair` tool set |
| `_tls.py` | Key pins and certificates, and FTL's 45-day renewal |
| `_config.py` | The saved files, the folder order, and loading and saving them |
| `_cli/` | The `gravitywell` command: `pi_holes.py`'s `PiHoles` hands out Pi-holes, and `errors.py` makes errors one line |
| `mcp.py` | The MCP server: access levels and areas |

Rules that span modules:

- The top-level `gravitywell` exports only the clients, the auth, `replicate`, `areplicate`, `combine_stats`, `acombine_stats`, `__version__` and `PIHOLE_VERSIONS`. `test_public_api.py` pins them.
- `gravitywell.models` is the one public path for a model. Model names are unique across areas, and models never import ClientX.
- Subcommands never load configs or build clients themselves: they ask `PiHoles`.
- Each subcommand's function is `<name>_command`, so the package's attributes stay its modules, which tests patch, such as `gravitywell._cli.setup.PiHole`.
- `import gravitywell` never imports click, and `import gravitywell._cli` never imports `gravitywell.mcp`. `test_cli.py` checks both in a fresh interpreter.
- `_cli/mcp.py` keeps `Access`'s values in its own `ACCESS_LEVELS`, as click 8.1 can't make choices of an enum's. `test_mcp.py` holds them to `Access`.
- The password is never a command-line option.
- `mcp-package/`'s launcher is one module that imports only gravitywell, as the Claude Desktop bundle runs a copy of it. Its versions stay `0.0.0`: `scripts/mcp_package.py` sets them.
- gravitywell never changes `webserver` settings itself.

## ClientX

Read ClientX from its public repo, as an outside user would: its [`llms.txt`](https://github.com/slatecipher/ClientX/blob/mainline/llms.txt) before writing endpoints, the [guide](https://github.com/slatecipher/ClientX/tree/mainline/docs) for each feature, and its source when the docs don't answer. When ClientX makes something awkward, say so before working around it: gravitywell doubles as ClientX's first real client, and a ClientX issue is often the better fix.

- Write each sync endpoint and its async twin in the same change.
- Tag each resource class, nested ones too, with its area, the name it's mounted as: `tags=["stats"]`. `--areas` keeps a tool by it, and `test_mcp.py` holds every tool to exactly one.
- Resource prefixes are relative to `/api`, and absolute when nested: `HistoryDatabase(prefix="/history/database")` on `History(prefix="/history")`.
- An endpoint returns a model of its whole body, named `<Endpoint>Response`, extending `BaseResponse`, which holds `took`. No `decoder=` unwraps an envelope, which would drop siblings such as `processed`. Model only the fields used.
- The one text body, a gravity update's output, goes through a `decoder=` into `GravityUpdate`, which has no `took` and so no `Response` suffix.
- Set `tool_options=ToolOptions(...)` where the HTTP method's hints are wrong, such as a `POST` that overwrites. Check new tools with `list_tools`.
- Mark a write destructive unless it only adds, as MCP defines `destructiveHint`: a restart, a flush or an overwrite counts. A wrong hint widens what `--access write` serves.
- A time range is `time_range: Annotated[TimeRange, Query()]`. ClientX spreads it into `from` and `until`, as Unix seconds. A serializer on a parameter raises `DefinitionError`, hence `datetime` with a validator rather than `AwareDatetime`.
- To guard an endpoint, or convert an argument ClientX can't send, give the raw request a private name, such as `_delete`, and make the public method a `@tool` that checks first and raises `ArgumentError`. `groups.delete()` refuses the Default group this way.
- Declare Pi-hole's `:batchDelete` paths as `":batchDelete"` on a resource with the area's prefix: ClientX joins a path that starts with `:` without a slash.

## Pi-hole

- Don't wrap `GET /api/info/client`, which echoes the session header, or `GET /api/auth`, which returns the session and CSRF token. `api.sessions` lists sessions by number only.
- Teleporter backups hold the password hashes, and a restore overwrites everything, so neither is an AI tool: both are plain methods over private endpoints. Do the same for any endpoint only code should call, or give it `include_in_tools=False`.
- A Teleporter restore restarts FTL about 2 seconds after it answers, for about 2 more. Code that calls the Pi-hole after one waits for `info.ftl()`'s uptime to drop.
- A `PATCH /api/config` that changes a setting an environment variable sets fails whole, with a `400`. The same value passes.
- With an application password, settings changes and the session endpoints answer `403` unless `webserver.api.app_sudo` is on. Say so in each such tool.
- Don't widen `api.config`'s allowlist to `webserver`, `files`, `misc` or the auth settings: a model could lock the user out. A config response carries the password hashes when `app_sudo` is on, so read only what's needed.
- FTL skips an unknown key in a `PATCH` silently, and answers one in a `GET` with an empty config, so `update` checks each key first.
- Pi-hole matches an array item exactly, so a delete looks up the stored entry first.
- Pi-hole's `PUT` replaces an item: a comment left out is removed, and `enabled` becomes `true`. Say so in each update tool. A domain rule moves with a `PUT` that names its current type and kind, hence `move()`.
- `PIHOLE_VERSIONS` (`_version.py`) records the release the endpoints were modeled on. The `Pi-hole releases` workflow opens an issue when Pi-hole has a newer one. Preview it with `uv run python scripts/pihole_releases.py --dry-run --modeled ftl=v6.8`.
- Read an endpoint's spec from the Pi-hole itself, at `/api/docs/specs/<area>.yaml`, and FTL's `src/api/` when it's vague. Where they disagree, accept what FTL sends, such as `failure` for `failed`.
- Brand rules: never call gravitywell "official", or suggest Pi-hole makes or supports it. Use "Pi-hole" only to say what it works with, and no Pi-hole logo or a lookalike.

## Tests

- Run against a real Pi-hole only when asked, with the password from `PIHOLE_PASSWORD`.
- Async tests use anyio, on asyncio only: anyio 4.10, the lowest allowed, also runs them on trio, which isn't installed.
- Endpoint tests use `conftest.py`'s `serve` and `sent` fixtures. Name its type in the module: `type Serve = Callable[[object], httpx2.MockTransport]`.
- A tool that calls several endpoints is tested with `route(bodies)`, which answers each path with its own body.
- `conftest.py` points `XDG_CONFIG_HOME` at an empty folder for the session, so no test reads the real saved Pi-holes. Every test that saves uses the `config_dir` fixture.
- `tls_server` is a real TLS server on 127.0.0.1, with certificates `tls_files` makes for each run, so the repo holds no Pi-hole certificates or keys.
- One test per rule, not per branch.

## Docs

- `README.md` is the PyPI page, so its links into `docs/` are absolute GitHub URLs. The pages link to each other relatively.
- `llms.txt` is a short index for AI assistants: detail goes in `docs/`.
- The reference's package names are generated from their docstrings, between `<!-- api: ... -->` comments: edit the docstring, then `make docs`.
- `test_docs.py` holds `docs/reference.md` to every public method, `docs/mcp.md`'s areas table to every tool's area, and `README.md`, `docs/compatibility.md` and `llms.txt` to `PIHOLE_VERSIONS`.
- A new endpoint goes in the reference's table for its area, with its Pi-hole endpoint and tool hint, and in its guide page.
- The logo is the wordmark in Noto Sans CJK JP Bold, converted to paths, with a `w` of two sky-blue chevrons. The README shows it with a `<picture>`, with the absolute light URL as PyPI's fallback.

## Conventions

@CONTRIBUTING.md is the source of truth for commit messages, branch names, pull request descriptions, labels, docstrings, and the release steps. Follow it for every commit and pull request, its Docstrings section for every docstring you write or change, and its Writing docs section for every page you write or change in `docs/` and the README. Keep this section, and the `@CONTRIBUTING.md` import in it, when rewriting this file.
