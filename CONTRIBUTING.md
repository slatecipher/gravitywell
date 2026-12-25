# Contributing to gravitywell

Thanks for your interest in gravitywell. It's a personal project maintained in spare time, so replies to issues and pull requests may take a while.

## Issues

- **Bugs:** include a minimal example that reproduces the problem, and what you expected to happen. Give your versions of:
  - Python, `gravitywell` and `clientx`.
  - Your Pi-hole, from `GET /api/info/version` or `api.info.version()`.
- **Features:** describe the use case first, then the solution you have in mind.

For anything bigger than a small fix, please open an issue to discuss it before you start on a pull request.

To report a security vulnerability, follow [SECURITY.md](SECURITY.md) instead of opening a public issue.

## Development setup

You need Python 3.12 or newer and [uv](https://docs.astral.sh/uv/). Fork the repository, clone your fork, and run:

```bash
uv sync --all-groups --reinstall-package gravitywell
make check   # lint, type check, and tests
```

uv installs the package in editable mode, so your changes to `src/` take effect right away. After changing `pyproject.toml`, run the `uv sync` command again: the package's metadata, such as `gravitywell.__version__`, is read from the installation.

Other useful commands:

```bash
make lint                                          # format and fix with ruff, then make docs
make typecheck                                     # pyright, strict on src/, docs_src/, scripts/ and mcp-package/
make test                                          # the tests, with a coverage report
make docs                                          # copy the samples in, fill the reference, write llms-full.txt
uv run pytest test/test_public_api.py::test_name   # one test
```

## Changing code

Write docstrings by [Docstrings](#docstrings), and pages in `docs/` and the README by [Writing docs](#writing-docs).

### Types

- New code in `src/` needs complete type annotations.
- Pyright checks these folders in strict mode:
  - `src/`, `docs_src/`, `scripts/`, `mcp-package/`.

### Tests

- Add a test for each new behavior and each bug fix. `make test` prints a coverage report, and CI fails under 95%.
- Tests never reach the network or a real Pi-hole. Send requests through `httpx2.MockTransport`, as ClientX's [testing guide](https://github.com/slatecipher/ClientX/blob/mainline/docs/testing.md) shows.
- Never put a Pi-hole password in code, tests or docs. Read it from an environment variable, such as `PIHOLE_PASSWORD`.
- Share test helpers as fixtures in `conftest.py`. pytest runs in `importlib` import mode, where test modules can't import each other.
- pytest also runs in strict mode, so these are errors:
  - An unregistered marker.
  - A duplicate parametrize ID.

### Formatting

- Ruff formats and lints the code, and `make lint` fixes most issues.
- Code wraps at 120 characters.
- Docstrings and comments wrap at 80, which Ruff checks as W505. `make lint` doesn't fix these: rewrap them yourself.

## Docstrings

Docstrings follow the [Google Python Style Guide](https://google.github.io/styleguide/pyguide.html#38-comments-and-docstrings), kept short. Leave out what the signature, type hints and names already say. Ruff checks the layout with its `D` rules and the Google convention.

### When to write one

- **Public modules, classes and complex functions:** always. A module's docstring says what it does, with an example.
- **Endpoints:** always, written for a model, as [Written for a model](#written-for-a-model) says.
- **Simple public functions:** one line only, such as `"""Do X."""`. Leave out the sections the signature makes obvious:
  - `Args:`, `Returns:`, `Raises:`.
- **Private helpers, such as `_helper`:** none, unless the logic is tricky or has side effects.
- **Standard dunder methods, such as `__str__`, `__repr__` and `__eq__`:** none. Ruff's D105 is off for this.
- **`__init__`:** only when it takes non-trivial arguments or has side effects. Ruff's D107 is off for this.
- **Test functions:** none. The name says what the test checks.

### Written for a model

Some docstrings reach AI models through ClientX's tools:

- An endpoint's docstring, up to its first section, is its tool's description.
- Its `Args:` entries describe the tool's arguments.
- A model's class docstring, and its fields' `Field(description=...)`, describe the tool's result.

Write them for a reader who sees nothing else, as ClientX's [guide](https://github.com/slatecipher/ClientX/blob/mainline/docs/tools.md#writing-descriptions-for-a-model) says:

- Start an endpoint's docstring with what it does, in one line.
- In the paragraph after it, say when to use it rather than a similar endpoint, and what to expect: side effects, limits and errors. `Returns:`, `Raises:` and the other sections never reach the model.
- Give each argument's and field's format, unit and allowed values, such as `v6.1` or seconds. Let types say what they can: a `Literal` lists the allowed values.

### Keeping it short

- Leave type hints, such as `(int)` or `(str)`, out of `Args:` and `Returns:`. The signature already shows them, to editors and models alike.
- Leave out filler, such as `name: The name.`
- Leave out `Args:` when every parameter is self-explanatory. When only one needs explaining, do it in the description: Ruff's D417 wants every parameter once there's an `Args:` section.
- Use the description for:
  - Why, and edge cases.
  - Units, such as seconds or milliseconds.
  - Mutations, and exceptions callers must handle.

### Layout

- Use triple double quotes.
- Wrap lines at 80 characters, though code wraps at 120. Ruff's W505 checks this, for comments too.
- Start with a one-line imperative summary that ends with a period, such as `"""Fetch the blocking status."""`. If more follows, put a blank line after it.
- Write section headers exactly as below. Indent their content 4 spaces, with a hanging indent for wrapped lines.
  - `Args:`, `Returns:`, `Yields:`, `Raises:`, `Attributes:`.
- Leave out `Returns:` for a function that returns `None`.

### Code and links

- Leave out links to pages. Editors and models show docstrings too, where a link to `connecting.md` goes nowhere.
- Mark code with single backticks, as in `` `name` ``. That's Markdown, which a model reads as meant; reStructuredText's double backticks reach it raw.
- A private helper that checks something names its exception in the summary, not in `Raises:`:

  ```python no-check
  """Raise `ArgumentError` if the group is the Default group."""
  ```

## Writing docs

The guide in `docs/` follows the shape of ClientX's [Writing docs](https://github.com/slatecipher/ClientX/blob/mainline/CONTRIBUTING.md#writing-docs): short sections, each a task with an example. [Pausing blocking](docs/blocking.md#pausing-blocking) follows every rule below, so compare a draft with it.

### Pages

- A guide page shows the common case of each task. Every option, limit and detail goes in the [API reference](docs/reference.md) or the method's docstring, which the page links to.
- The README shows each feature once, in a few lines, and links to its page.
- The [API reference](docs/reference.md) shows each of the package's names from its docstring. Write the docstring, mark the name's place with a block, and `make docs` fills it:

  ```markdown
  <!-- api: gravitywell.tls.pihole_key -->
  <!-- /api -->
  ```

- The reference's method tables are written by hand. A new endpoint goes in its area's table.
- `llms.txt` links every page in `docs/`, but the guide's index. `make docs` joins it and those pages into `llms-full.txt`, so add a new page to `llms.txt`, and don't edit `llms-full.txt`.
- Say "Pi-hole" only to name what gravitywell works with. Never suggest that Pi-hole makes or supports gravitywell.

### Sections

- Name a section for the reader's task, such as "Pausing blocking", not for the method, `set_blocking`.
- Open with one sentence that says when you'd want it and what to use, then show the example.
- Give each variation its own sentence and example, under its own heading if it's a task of its own.
- Keep a section to about 100 words of prose. A longer one usually holds two tasks.
- Put edge cases last, in a GitHub alert, or move them to the reference:
  - `> [!NOTE]` or `> [!TIP]`, for most.
  - `> [!WARNING]`, for what can lock you out or lose data.

### Sentences and lists

- Write one fact per sentence, and one point per bullet. Most sentences fit in 15 words.
- Give the reason in a clause, not a paragraph: "A Pi-hole allows only a few sessions, so reuse the client."
- Open a bullet that names a case with the case in bold, then explain it.
- Put a list of names, such as methods, settings or errors, in a sub-bullet under its point, never in parentheses or mid-sentence:

  ```markdown
  - **Settings changes need `app_sudo`.** With an application password, the Pi-hole answers 403 without it.
    - Methods: `api.config.update()`, `api.sessions.delete()`.
  ```

- Recommend with the reason and the trade-off, rather than "Don't ...". Keep hard rules for what fails, such as what raises `ArgumentError`.
- Write "gravitywell", not "we": "What gravitywell leaves out".
- Keep inline code to a name or a short value, such as `api.dns.blocking()` or `timer=300`. Put a call, a setting or an error message in a block after the sentence that introduces it.

### Samples

- Write each example as a module in `docs_src/<page>/<name>.py`. Ruff and pyright check it like other code, and `test/test_docs.py` runs it up to its first request.
- A page shows a copy of the sample after a comment that names its file:

  ```markdown
  <!-- docs_src/blocking/pause.py -->
  ```

- Edit the file, not the copy, then run `make docs`. `make lint` and `make check` run it too.
- The tests fail while:
  - A copy is out of date.
  - A ```` ```python ```` block has no file.
- Fence a block that's deliberately incomplete as ```` ```python no-check ````.
- Keep a sample to what its section shows. Give a variation its own small sample, rather than a comment in a larger one.
- Read the password from the environment, as `os.environ["PIHOLE_PASSWORD"]`, and use a placeholder address, such as `http://pi.hole` or `192.168.1.2`.

## Pull requests

- Keep each pull request to one change, on a branch named `<type>/<short-description>`, such as `feat/blocking`.
- In the description, say what changed, why, and how you tested it. If it resolves an issue, add `Closes #N`.
- For a change users will notice, add an entry under `## [Unreleased]` in [CHANGELOG.md](CHANGELOG.md). Update these too, where they describe the behavior:
  - [README.md](README.md), the guide in [docs/](docs/README.md), and [llms.txt](llms.txt).
  - The [API reference](docs/reference.md), for a new endpoint.
- CI must pass:
  - Lint and type check.
  - Tests on Python 3.12 to 3.15, and on the lowest supported dependency versions.
  - A build of the package.
- Pull requests are squash-merged, each into one commit on `mainline`. Its subject is the pull request's title, or the commit's subject if there's only one commit, so write both in the format below.

## Commit messages

A subject line, a blank line, then a bullet list of the changes. Put any note, such as "No behavior changes", as the last bullet.

```
<type>: <Summary in the imperative, capitalized, no period>

- First change
- Second change
- Note
```

For example:

```
feat: Add the blocking status endpoints

- Add `api.dns.blocking()` and `api.dns.set_blocking()`, sync and async.
- Model the status as a `Literal` of the four values Pi-hole returns.
```

| Type | Use for | Label |
|---|---|---|
| `feat` | New features and public API | `enhancement` |
| `fix` | Bug fixes | `bug` |
| `docs` | Documentation only | `documentation` |
| `refactor` | Internal changes with no change in behavior | `refactor` |
| `ci` | GitHub Actions workflows and Dependabot configuration | `ci` |
| `chore` | Packaging, tooling, and dependency updates | `maintenance` |

## Labels

The maintainer applies the labels, each type's from the table above. Two more mark special cases:

- `breaking change`: the change can break code that uses gravitywell. Say so in the pull request description and in the changelog entry.
- `release`: preparing or publishing a release.

Dependabot's update pull requests get the `dependencies` label automatically.

## Releasing (maintainer)

`.github/workflows/release.yml` publishes to PyPI with Trusted Publishing, so no API tokens are stored.

1. On an up-to-date `mainline` with a clean working tree, run `make release-pr`. It needs the `gh` CLI, logged in. It:
   - Works out the next version from `## [Unreleased]` in `CHANGELOG.md`, by the rules in [Versions](#versions).
   - Renames that section to `## [X.Y.Z] - YYYY-MM-DD`.
   - Sets `version` in `pyproject.toml` with the latest uv, which relocks.
   - Commits on `chore/release-X.Y.Z`, pushes, and opens the release pull request.
   - Creates a draft GitHub release, `vX.Y.Z`, with the version's changelog section as its notes.

   To choose the version yourself, run `make release-pr VERSION=X.Y.Z`.
2. Review the pull request and merge it. If you change the changelog in it, update the draft's notes:

   ```bash
   uv run python scripts/release.py notes X.Y.Z | gh release edit vX.Y.Z --notes-file -
   ```

3. Optionally, do a dry run, which builds `mainline` and publishes it to TestPyPI only:

   ```bash
   gh workflow run release.yml
   ```

4. Right after merging, publish the draft release, on GitHub or with:

   ```bash
   gh release edit vX.Y.Z --draft=false
   ```

   That tags `vX.Y.Z` on `mainline` and starts the Release workflow, which:
   - Checks that the tag matches the project version.
   - Builds and smoke-tests the package.
   - Publishes it to TestPyPI.
   - Waits for your approval on the `pypi` environment, then publishes it to PyPI.
   - Asks for approval again, then publishes `gravitywell-mcp` to PyPI.
   - Attaches the Claude Desktop bundle to the release, and updates the MCP Registry.

### The MCP package

`mcp-package/` holds the sources of the `gravitywell-mcp` package, the Claude Desktop bundle and the MCP Registry entry. Their version is a `0.0.0` placeholder: `make mcp-package` builds them into `dist-mcp/` with gravitywell's version.

Before the first release with it, add a pending publisher for `gravitywell-mcp` on PyPI, with this repository, `release.yml` and the `pypi` environment.

### Versions

gravitywell follows [Semantic Versioning](https://semver.org/). Before 1.0:

- **A patch** has only fixes, such as 0.1.0 to 0.1.1.
- **A minor version** has a new feature or a breaking change, such as 0.1.1 to 0.2.0. Label breaking changes `breaking change`, and call them out in the changelog.
- **Choose the version when releasing,** from everything under `## [Unreleased]`, not in each pull request. `make release-pr` makes it a patch if `[Unreleased]` has only `Fixed` or `Security` sections, and a minor version otherwise.
- **Docs changes** don't need a release: the guide in `docs/` is read on GitHub.
- **A README change** reaches PyPI with the next release, since PyPI shows the README from the last one. Release a patch for it only if the PyPI page is wrong in a way that can't wait.

## License

By contributing, you agree that your contributions are licensed under the [MIT License](LICENSE).
