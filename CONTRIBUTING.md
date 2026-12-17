# Contributing to mythtv-mcp

Bug reports, fixes, feature suggestions, tests, and documentation improvements are welcome. Please read these guidelines before opening an issue or pull request.

## Reporting bugs and suggesting features

Use the [GitHub issue tracker](https://github.com/charrus/mythtv-mcp/issues). Check open and recently closed issues first to avoid duplicates.

For a bug report, include:

- Steps to reproduce the problem, with expected and actual behaviour.
- The project version or commit, Python version, and operating system.
- Your MythTV backend version and the MCP client and transport you use (stdio or Streamable HTTP).
- Relevant error messages and a minimal, sanitised configuration or synthetic response that reproduces the problem.
- Any local modifications relevant to the issue.

Remove API tokens, credentials, private hostnames, and personal recording or scheduling metadata before sharing logs or examples. Do not attach raw backend responses containing private data.

For a feature request, explain the use case and proposed behaviour. Discuss substantial changes in an issue before starting work, especially changes to the tool surface, dependencies, or deployment model. This project is a small, read-only-by-default adapter for the MythTV Services API, not a general-purpose API proxy or database client.

## Development setup

You need Git, Python 3.11 or newer, and [uv](https://docs.astral.sh/uv/). The repository's `.python-version` selects Python 3.11 for local development; CI tests Python 3.11 and 3.12.

Fork the repository on GitHub, clone your fork, and create a branch from the latest upstream `main`:

```sh
git clone https://github.com/YOUR-USERNAME/mythtv-mcp.git
cd mythtv-mcp
git remote add upstream https://github.com/charrus/mythtv-mcp.git
git fetch upstream
git switch -c your-change upstream/main
uv sync --locked
```

Replace `YOUR-USERNAME` and `your-change` with your GitHub username and a descriptive branch name. `uv sync --locked` installs the project and its development dependencies.

### Repository layout

- `src/mythtv_mcp/`: backend client, response validation, and MCP server.
- `tests/`: client, server, capability, safety, and MCP transport tests.
- `README.md`: installation, configuration, tool contracts, and safety boundaries.
- `SKILL.md`: companion agent guidance for using the exposed tools.
- `.github/workflows/ci.yml`: automated checks.

See the [README](README.md) for manual server setup. Automated tests use synthetic responses and loopback servers; they do not require a live MythTV backend or API token. Never point automated tests at a household backend or database.

## Making changes

Follow the existing Python style and use Ruff for linting and formatting. Keep changes focused; avoid unrelated refactoring or formatting.

- Add regression tests for bug fixes and tests for new behaviour, including invalid inputs and failure cases.
- Preserve the method/endpoint allowlists, opt-in write gate, preview/confirmation binding, fixed backend origin, bounded requests and responses, and sanitised errors. Do not introduce arbitrary endpoint forwarding or database access. Any new write requires contract review, safe defaults, stale-state checks, post-write verification and synthetic protocol tests.
- Never add deletion/removal endpoints for schedules or recorded files. Rule removal requests must use reversible activation, with exact rule-ID preview and preservation readback. Do not use `UpdateRecordSchedule` as a partial update: stock 35/36 resets omitted values. See [write contracts](docs/write-contracts.md) for the dedicated activation endpoints and recurring matching/filter semantics. Test recurring creation, both activation directions, stale/expired tokens, malformed responses, unknown outcomes and deletion-allowlist rejection over synthetic transports.
- Keep stdio as the default transport and reserve stdout for MCP messages. Streamable HTTP must remain loopback-only; it does not authenticate incoming clients.
- Verify MythTV method names, parameters, and response wrappers against the relevant Services API contracts. Keep recording IDs distinct from recording-rule IDs and programme times distinct from recording times.
- Update `README.md` when configuration, compatibility, or public behaviour changes. Update `SKILL.md` when tool usage or agent-facing guidance changes.
- Use `uv add` for runtime dependencies or `uv add --dev` for development dependencies, and include the resulting `pyproject.toml` and `uv.lock` changes together. Do not edit the lockfile by hand.
- Keep secrets and private backend data out of source, fixtures, logs, and commits.

### Run the checks

Before submitting a pull request, run the same checks used by CI:

```sh
uv sync --locked
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked pytest
uv build --no-sources
```

To apply formatting locally, run `uv run --locked ruff format .`, then review the diff. You can run a focused test file while developing, for example `uv run --locked pytest tests/test_client.py`, but run the full suite before submitting code changes.

Synthetic tests verify the implementation, not compatibility with every MythTV installation. If you also test manually against your own backend, report the backend version and methods exercised separately from the automated test results.

## Submitting a pull request

1. Check existing open and recently merged [pull requests](https://github.com/charrus/mythtv-mcp/pulls) for overlapping work.
2. Make your changes on a focused branch based on the latest upstream `main`.
3. Add or update tests and documentation as appropriate, and run the checks above.
4. Review your diff for unrelated changes, secrets, and private metadata.
5. Open a pull request against `charrus/mythtv-mcp`'s `main` branch with a clear title and description.

Explain what changed and why, link any related issue, and list the checks you ran and their results. Call out compatibility changes or limitations explicitly. Keep the pull request small enough to review, and respond to review feedback before merging.

For help with the GitHub workflow, see [forking a repository](https://docs.github.com/en/get-started/exploring-projects-on-github/contributing-to-a-project) and [creating a pull request from a fork](https://docs.github.com/en/pull-requests/collaborating-with-pull-requests/proposing-changes-to-your-work-with-pull-requests/creating-a-pull-request-from-a-fork).

## Finding something to work on

Browse the issue tracker for bugs and feature requests. Documentation corrections, clearer error messages, and additional tests are useful contributions too. If an issue is already being worked on, coordinate there before starting overlapping work.

## Community expectations

Be respectful and constructive in issues, pull requests, and reviews. Focus feedback on the work, welcome contributors with different levels of experience, and respect other people's privacy.

## Reporting security issues

Do not disclose exploitable vulnerabilities, credentials, or private backend data in public issues or pull requests. If GitHub's private vulnerability reporting is enabled, use **Security → Report a vulnerability** on this repository. Otherwise, ask the maintainer for a private reporting channel without including vulnerability details in the public request.

## Licensing

This project is licensed under the [MIT License](LICENSE). By submitting a contribution, you agree that it can be distributed under that license. Only contribute material you have the right to share, and retain applicable copyright and licence notices for third-party material.
