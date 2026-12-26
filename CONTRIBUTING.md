# Contributing to streamkit

Thanks for helping! Contributions of every size are welcome: bug fixes, tests, docs, new ingest formats, OBS helpers and dashboard improvements.

This guide explains how to set up the project, how the code is organised and what a good pull request looks like. Every contributor follows the same rules.

New to the codebase? Start with the [architecture diagram and module map](docs/architecture.md).
For a new CLI subcommand, follow the [contributor recipe](docs/adding-a-command.md).

## Good places to start

- [Open `good first issue`s](https://github.com/saftman/streamkit/labels/good%20first%20issue) are small, self-contained and have clear acceptance criteria.
- [Open `help wanted` issues](https://github.com/saftman/streamkit/labels/help%20wanted) are bigger features where maintainer feedback is available.
- Issues labelled **`documentation`** need no Python knowledge.

**Claim the issue before you start:** comment on the issue with your plan and wait until a maintainer assigns it to you. Take one issue at a time where possible. Check open pull requests first so nobody does the same work twice. If an issue is unclear, ask in the issue.

### Start here: curated beginner issues

These 13 issues are small, independent and ready for a first contribution. They are unassigned at the time of this review. Pick one that fits your interests, comment on it with your plan, and wait for a maintainer to assign it. If an issue is already claimed, choose another from the [good first issue label](https://github.com/saftman/streamkit/labels/good%20first%20issue). Maintainers refresh this shortlist after merges.

| Issue | Area | Good fit for | What you will do |
|---|---|---|---|
| [#60](https://github.com/saftman/streamkit/issues/60) | Design / frontend | SVG and UI work | Replace text glyph controls with one consistent inline SVG icon set. |
| [#61](https://github.com/saftman/streamkit/issues/61) | Design | Graphic design | Create a 1280 by 640 GitHub social preview banner and README hero graphic from the existing brand assets. |
| [#62](https://github.com/saftman/streamkit/issues/62) | Design | Icon design | Draw eight category icons for the Tool Library and toolkit navigation, plus a preview sheet. |
| [#63](https://github.com/saftman/streamkit/issues/63) | Documentation | Technical writing | Add an architecture diagram and module map for the current codebase. |
| [#64](https://github.com/saftman/streamkit/issues/64) | Documentation | Python and writing | Document the public Python API in ingest, presets, OBS, watchdog and registry modules. |
| [#65](https://github.com/saftman/streamkit/issues/65) | Documentation | Writing and onboarding | Write a step-by-step recipe for adding a new CLI subcommand. |
| [#66](https://github.com/saftman/streamkit/issues/66) | Documentation | Visual storytelling | Capture a short quickstart GIF or screenshot walkthrough and add text fallback steps. |
| [#67](https://github.com/saftman/streamkit/issues/67) | Testing | Python testing | Add focused tests for dashboard static files, missing paths and shutdown-header protection. |
| [#68](https://github.com/saftman/streamkit/issues/68) | Design | Illustration and UX | Create an empty-state, loading and error illustration kit with copy guidelines. |
| [#54](https://github.com/saftman/streamkit/issues/54) | Documentation | Streaming knowledge | Write a troubleshooting guide and encoder examples for OBS, MediaMTX and ffmpeg. |
| [#33](https://github.com/saftman/streamkit/issues/33) | Frontend / docs | Small UI and copy fix | Clarify simulated dashboard controls and labels so users know what is local. |
| [#40](https://github.com/saftman/streamkit/issues/40) | Frontend | JavaScript | Pause chart sampling and redraws when the tab is hidden or the Stream Keys page is open. |
| [#36](https://github.com/saftman/streamkit/issues/36) | Frontend | JavaScript and UX | Add a Clear all stream keys action and a remember-on-this-device option. |

## Development setup

```bash
git clone https://github.com/saftman/streamkit.git
cd streamkit
python -m pip install -e .
python -m unittest discover -s tests -v
```

Requirements: Python 3.9 or newer. The runtime has **no third-party dependencies** (standard library only). Do not add dependencies unless an issue explicitly asks for it.

You do not need to install the package to run the tests; Python 3.9 or newer is enough. The editable install above adds the `streamkit` command. On Windows, if `python` is not available, use `py -3` instead.

Run the local dashboard:

```bash
python -m streamkit dashboard --port 8765
# open http://127.0.0.1:8765/
```

## Project architecture

StreamKit is an offline toolkit. The Python package contains small, focused modules, a command-line interface and a local web server. Nothing connects to a cloud service.

| Path | Purpose |
|---|---|
| `streamkit/ingest.py` | Parse and mask RTMP(S)/SRT/SRTLA ingest URLs |
| `streamkit/presets.py` | Bitrate presets, portrait presets and ingest ceiling checks |
| `streamkit/obs.py` | obs-websocket 5 Identify payloads, connection URLs and BRB scene collections |
| `streamkit/obs_probe.py` | Stdlib obs-websocket 5 connection test and scene discovery for setup |
| `streamkit/setup.py` | Guided setup config, private store, ingest endpoints, verification and redacted diagnostics |
| `streamkit/watchdog.py` | Stream-drop state machine for BRB scene switching |
| `streamkit/cli.py` | `streamkit` command-line entry point, including `streamkit setup` |
| `streamkit/server.py` | Local stdlib HTTP server for the dashboard |
| `streamkit/web/` | Dashboard HTML, CSS and JavaScript (no build step) |
| `tests/` | `unittest` tests |

Data flow:

- The CLI parses arguments and calls the library modules. Library functions are pure or small state machines so they are easy to test.
- The dashboard server serves the static files from `streamkit/web/` on `127.0.0.1` and provides a shutdown endpoint. The browser stores dashboard state in `localStorage`.
- The dashboard does not control OBS or start an encoder yet. Clearly label simulated or estimate data; never present mock data as real measurements.

When you add a module, update this table and add focused tests under `tests/`.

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

Use short lowercase descriptions with hyphens, for example `fix/srt-zero-latency`. Delete your own task branch after your pull request is merged. For forks, use the same naming for your fork branch. Do not force-push or reset shared branches.

## Making a change

1. Fork the repository (or create a branch if you have write access) and create a branch from `main`, for example `git checkout -b fix/short-description`.
2. Keep the change small and focused on one issue.
3. Add or update tests for behaviour changes. Put tests in `tests/test_streamkit.py` or in a dedicated test file under `tests/`. Bug fixes must include a regression test that fails before the fix.
4. Run the checks locally.
5. Commit with a clear message that says what changed and why, for example `fix: mask URL credentials in mask_ingest` or `feat: add vertical bitrate presets`.
6. Open a pull request against `main`, link the issue (`Fixes #12`) and describe what you changed and how you tested it.

Before opening a pull request, sync your branch with the latest `main`:

```bash
git fetch origin
git rebase origin/main
```

If `main` moves while your pull request is open, rebase again and re-run the tests. Files such as `tests/test_streamkit.py` change often, so check for conflicts early. Keep each pull request focused on one issue to make review and rebasing quick.

## Testing requirements

Run the unit tests for any code change:

```bash
python -m unittest discover -s tests -v
```

If you change dashboard JavaScript, also run:

```bash
node --check streamkit/web/app.js
```

If you change packaging or add files to `streamkit/web/`, check that a built wheel still contains them:

```bash
python -m pip wheel --no-deps -w dist .
python -m zipfile -l dist/streamkit-*.whl | grep streamkit/web/
```

- CI runs the test suite on Ubuntu with Python 3.9, 3.10, 3.11, 3.12 and 3.13.
- Add a regression test for every bug fix. The test should fail before the fix.
- **First pull request from a fork:** GitHub may hold the first CI run as `action_required` until a maintainer approves the workflow once. This is a repository security setting, not a failure in your change. If checks have not started after a while, leave a short comment on the pull request so a maintainer can approve the run. Later pull requests from the same contributor usually run without this extra step.
- Keep tests deterministic and offline. Do not depend on a live OBS instance or a real network connection unless the test is explicitly marked and skipped when unavailable.
- For UI or CLI behaviour, include manual test steps in the pull request when automated tests are not practical.
- Never use real stream keys, hostnames or other secrets in tests, logs, screenshots or issues.

## Code quality standards

- Python: follow PEP 8, use type hints where they help, include `from __future__ import annotations`, and keep the runtime standard-library only.
- Keep functions small and focused. Raise `ValueError` with a useful message that includes the bad value for invalid input.
- Handle realistic edge cases: empty input, missing data, invalid URLs, ports and numeric bounds, file errors and timeouts.
- Keep error messages and output stable where tests and users rely on them. Error output goes to stderr and uses a clear `error:` prefix in the CLI.
- Dashboard: plain HTML, CSS and JavaScript, no frameworks, no CDN links, works offline. Escape user text before you insert it into `innerHTML`. Keep `node --check streamkit/web/app.js` passing.
- Do not weaken security controls, such as the shutdown request header check, to make a test or feature easier.
- Do not include secrets, real stream keys or personal paths in code, tests or documentation.
- Update the README, CLI help and release notes when behaviour or user-facing options change.

## Pull request requirements

- One focused change per pull request, linked to an issue.
- Fill out the pull request template, including the test commands you ran.
- All required CI checks must pass: the `CI` workflow runs `python -m unittest discover -s tests -v` and `node --check streamkit/web/app.js`.
- Resolve all review comments before merge. If a concern is out of scope, ask for a follow-up issue.
- Pull requests are merged with **squash merge**. Your authorship is preserved in the squashed commit. Add `Co-authored-by:` trailers if several people worked on the change.
- A maintainer reviews every pull request. A review request is not an approval; wait for the checks and the review.
- Do not merge a change only because someone says it passes. Confirm the CI run on the exact commit or run the checks yourself.
- Report security problems privately as described in [SECURITY.md](SECURITY.md), not in a public pull request or issue.

## Review and QA

Every change is verified independently before merge:

- A reviewer reads the full diff and runs the relevant checks on the exact commit, or confirms the CI run on that commit.
- QA and security fixes are checked against the original failure or a reproducible test case whenever possible.
- Reviewers may ask for changes or a regression test. A pull request is merged only when checks pass and all concerns are resolved.
- If a fix cannot be tested in the current environment (for example a live OBS connection), say so clearly in the pull request and document the manual test steps.

## Contributor assignment and recognition

- Comment on an issue before you start. A maintainer assigns the issue to you so nobody does the same work twice.
- Take one issue at a time where possible. Check open pull requests and recent comments first. If the issue is already taken, pick another issue or offer to help.
- Maintainers keep a set of well-scoped issues for new contributors and label them `good first issue` or `help wanted`.
- Do not use mass mentions or recruitment spam.
- Contributors are credited in the README contributors list and in release notes. Their authorship is kept in squash commits, and `Co-authored-by:` trailers are added when several people worked on one change.
- If you contributed without opening a pull request (for example through a detailed bug report or reproduction), mention it in the release notes if it materially helped.

## Branch cleanup policy

- After a pull request is merged, the repository automatically deletes its head branch.
- Branches with unmerged work, active contributor branches and fork branches are not deleted automatically by the maintainer.
- The maintainer reviews stale branches and asks the owner before deleting a branch that contains unmerged work.
- Contributors can delete their own fork branch after merge.

## Release procedure

Releases are prepared by maintainers in a `release/version` branch and pull request:

1. Update `streamkit.__version__` (single source of truth), `CHANGELOG.md` and add `docs/releases/<tag>.md` (for example `docs/releases/v0.1.0-alpha.1.md`).
2. Open a pull request, pass CI and merge it to `main`.
3. Push a tag on the `main` commit (for example `v0.1.0-alpha.1`). The release workflow maps `v0.1.0-alpha.N` to version `0.1.0aN` through `scripts/release/release_meta.py`.
4. The `Release` workflow runs tests and smoke tests, builds all downloads, and creates a **draft** prerelease with checksums.
5. The repository owner reviews and publishes the release. Never move or delete existing tags or published releases.
6. Before tagging, run the full test suite and the release smoke tests. Document known limitations and checksums.

## Reviews and labels

A maintainer usually responds within a few days. Labels:

- `good first issue` – small, well-scoped first contribution
- `help wanted` – larger feature, help welcome
- `bug`, `enhancement`, `documentation`, `testing` – the type of work
- `needs info` – waiting for the reporter

## License and conduct

By contributing you agree that your work is released under the MIT License and that you follow the [Code of Conduct](CODE_OF_CONDUCT.md).
