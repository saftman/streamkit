# Contributing to streamkit

Thanks for helping! Contributions of every size are welcome: bug fixes, tests, docs, new ingest formats, OBS helpers and dashboard improvements.

The repository rules for agents and maintainers are in [AGENTS.md](AGENTS.md). This guide is the contributor version.

## Good places to start

- [Open `good first issue`s](https://github.com/saftman/streamkit/labels/good%20first%20issue) are small, self-contained and have clear acceptance criteria.
- [Open `help wanted` issues](https://github.com/saftman/streamkit/labels/help%20wanted) are bigger features where maintainer feedback is available.
- Issues labelled **`documentation`** need no Python knowledge.

**Claim the issue before you start:** comment on the issue with your plan and wait until a maintainer assigns it to you. One issue per contributor where possible. Check open pull requests first so nobody does the same work twice. If an issue is unclear, ask in the issue.

## Development setup

```bash
git clone https://github.com/saftman/streamkit.git
cd streamkit
python -m pip install -e .
python -m unittest discover -s tests -v
```

Requirements: Python 3.9 or newer. The runtime has **no third-party dependencies** (standard library only). Do not add dependencies unless an issue explicitly asks for it.

Run the local dashboard:

```bash
python -m streamkit dashboard --port 8765
# open http://127.0.0.1:8765/
```

## Project layout

| Path | Purpose |
|---|---|
| `streamkit/ingest.py` | Parse and mask RTMP(S)/SRT/SRTLA ingest URLs |
| `streamkit/presets.py` | Bitrate presets and ingest ceiling checks |
| `streamkit/obs.py` | obs-websocket 5 Identify payloads and BRB scene collections |
| `streamkit/watchdog.py` | Stream-drop state machine |
| `streamkit/server.py` | Local stdlib HTTP server for the dashboard |
| `streamkit/web/` | Dashboard HTML, CSS and JavaScript (no build step) |
| `streamkit/cli.py` | `streamkit` command line entry point |
| `tests/` | `unittest` tests |

## Branch naming

`main` is stable. Never push directly to `main`. Create one branch per task from the latest `main`:

| Prefix | Use for |
|---|---|
| `feat/description` | New features |
| `fix/description` | Bug fixes |
| `qa/description` | QA, security and regression test work |
| `docs/description` | Documentation |
| `ci/description` | CI and build tooling |
| `release/version` | Release preparation (for example `release/v0.1.0-alpha.1`) |

Use short lowercase descriptions with hyphens, for example `fix/srt-zero-latency`. Delete your own task branch after your pull request is merged.

For forks, the same naming applies to your fork branch. Do not force-push or reset shared branches.

## Making a change

1. Fork the repository (or create a branch if you have write access) and create a branch from `main`, for example `git checkout -b fix/short-description`.
2. Keep the change small and focused on one issue.
3. Add or update tests for behaviour changes (`tests/test_streamkit.py` or a dedicated test file in `tests/`). Bug fixes should include a regression test that fails before the fix.
4. Run the checks locally:

```bash
python -m unittest discover -s tests -v
node --check streamkit/web/app.js   # only if you changed JavaScript
```

If you change packaging or add files to `streamkit/web/`, check that a built wheel still contains them:

```bash
python -m pip wheel --no-deps -w dist .
python -m zipfile -l dist/streamkit-*.whl | grep streamkit/web/
```

5. Commit with a clear message, for example `fix: mask URL credentials in mask_ingest` or `feat: add vertical bitrate presets`.
6. Open a pull request against `main`, link the issue (`Fixes #12`) and describe what you changed and how you tested it.

## Pull request requirements

- One focused change per pull request, linked to an issue.
- Fill out the pull request template, including the test commands you ran.
- All required CI checks must pass: the `CI` workflow runs `python -m unittest discover -s tests -v` and `node --check streamkit/web/app.js` on Ubuntu with Python 3.9, 3.10, 3.11, 3.12 and 3.13.
- Resolve all review comments before merge. If a concern is out of scope, ask for a follow-up issue.
- Pull requests are merged with **squash merge**. Your authorship is preserved in the squashed commit. Add `Co-authored-by:` trailers if several people worked on the change.
- A maintainer reviews every pull request. Automated review requests are only a reminder; independent verification is still required.
- Do not merge an AI-generated change only because another AI says it works. Verify the diff and run the checks.
- Report security problems privately as described in [SECURITY.md](SECURITY.md), not in a public pull request or issue.

## Independent QA

Every change is verified independently before merge:

- A reviewer reads the full diff and runs the relevant checks on the exact commit, or confirms the CI run on that commit.
- QA and security fixes are checked against the original failure or a reproducible test case by the QA reviewer whenever possible.
- Reviewers may ask for changes or a regression test. A pull request is merged only when checks pass and all concerns are resolved.

## Branch cleanup policy

- After a pull request is merged, the repository automatically deletes its head branch.
- Branches with unmerged work, active contributor branches and fork branches are never deleted automatically by the maintainer.
- The maintainer reviews stale branches and asks the owner before deleting a branch that contains unmerged work.
- Contributors can delete their own fork branch after merge.

## Release procedure

Releases are prepared by maintainers in a `release/version` branch and pull request:

1. Update `streamkit.__version__` (single source of truth), `CHANGELOG.md` and add `docs/releases/<tag>.md` (for example `docs/releases/v0.1.0-alpha.1.md`).
2. Open a pull request, pass CI and merge it to `main`.
3. Push an annotated or lightweight tag on the `main` commit (for example `v0.1.0-alpha.1`). The release workflow maps `v0.1.0-alpha.N` to version `0.1.0aN`.
4. The `Release` workflow runs tests and smoke tests, builds all downloads, and creates a **draft** prerelease with checksums.
5. The repository owner reviews and publishes the release. Never move or delete existing tags or published releases.

## Multi-agent work

Some work is done by AI agents: Nemotron (Lead Developer), Freebuff 1 (QA and Security Engineer) and Freebuff 2 (Repository Maintainer and Community Manager). They coordinate in the shared `StreamKit-Team/` folder next to the repository. Agents follow [AGENTS.md](AGENTS.md). If you are an agent, check open issues and pull requests before starting, and do not make repository administration changes without the maintainer role.

## Style

- Python: PEP 8, type hints where they help, `from __future__ import annotations`, no runtime dependencies.
- Keep error messages useful: raise `ValueError` with the bad value for invalid input.
- Dashboard: plain HTML/CSS/JS, no frameworks, no CDN links, works offline. Escape user text before inserting it into `innerHTML`.
- Do not include secrets or real stream keys in tests, screenshots or issues. Report security problems privately as described in [SECURITY.md](SECURITY.md).

## Reviews and labels

A maintainer usually responds within a few days. Labels:

- `good first issue` – small, well-scoped first contribution
- `help wanted` – larger feature, help welcome
- `bug`, `enhancement`, `documentation`, `testing` – the type of work
- `needs info` – waiting for the reporter

By contributing you agree that your work is released under the MIT License and that you follow the [Code of Conduct](CODE_OF_CONDUCT.md).
