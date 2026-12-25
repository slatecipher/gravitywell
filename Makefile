.PHONY: lint lint-ci typecheck typecheck-tests test test-ci docs check mcp-package release-pr

# Formats and fixes, then updates the docs from the formatted code.
lint:
	uv run ruff format src test docs_src scripts mcp-package
	uv run ruff check --fix src test docs_src scripts mcp-package
	$(MAKE) docs

lint-ci:
	uv run ruff format --check src test docs_src scripts mcp-package
	uv run ruff check src test docs_src scripts mcp-package

# Gates CI. Paths on the command line override `include` in pyproject.toml,
# so this stays scoped to the shipped package, the docs' samples and scripts.
typecheck:
	uv run pyright src docs_src scripts mcp-package

# Advisory: reported in CI via continue-on-error, never blocks a merge.
typecheck-tests:
	uv run pyright test

test:
	uv run pytest

# CI fails below 95% line coverage, so new code arrives with its tests. Only here: local runs of
# a single test file would always fall short.
test-ci:
	uv run pytest --cov=gravitywell --cov-report=term-missing --cov-fail-under=95

# Copies each sample in docs_src/ into the code block that shows it in the docs,
# fills docs/reference.md's generated blocks from the docstrings, then joins
# llms.txt and the pages it lists into llms-full.txt.
docs:
	uv run python scripts/sync_docs.py
	uv run python scripts/api_reference.py
	uv run python scripts/llms_full.py

check: lint typecheck test

# Builds the gravitywell-mcp package, the Claude Desktop bundle and the MCP
# Registry entry into dist-mcp/. It publishes nothing.
mcp-package:
	uv run python scripts/mcp_package.py

# Opens the release pull request and its draft release, with the version the
# changelog calls for, or VERSION=X.Y.Z. See "Releasing" in CONTRIBUTING.md.
release-pr:
	uv run python scripts/release.py pr $(if $(VERSION),--version $(VERSION))
