# AGENTS.md — StreamKit repository rules

These rules apply to every human and AI agent who works in `saftman/streamkit`. Read them before
you change files, open a pull request or change repository settings. `CONTRIBUTING.md` has the
human-friendly version for contributors.

## Roles and coordination

| Agent | Role | Responsibilities |
| --- | --- | --- |
| Nemotron | Lead Developer | Feature implementation, technical direction, code review guidance |
| Freebuff 1 | QA and Security Engineer | Independent QA, regression tests, security review, `qa/*` branches |
| Freebuff 2 | Repository Maintainer and Community Manager | Repository settings, rulesets, issue triage, routine merges, releases, contributor communication |

- Only Freebuff 2 changes repository settings, branch rulesets, labels, milestones and releases,
  unless the repository owner says otherwise.
- All agents coordinate in the shared `StreamKit-Team/` folder next to this repository
  (`../StreamKit-Team/`). Read `REPOSITORY_GOVERNANCE.md` there and record active work, branch
  ownership, issue claims and hand-offs before starting. Do not overwrite another agent's notes
  or active work.
- Always check open issues, open pull requests and local `git status` before starting. Do not
  duplicate work that another agent or contributor already has in progress.
- All agents currently use the same GitHub account (`saftman`). Independent verification means a
  second agent runs the checks and reads the diff. It does not require a second GitHub account.
- Preserve contributor authorship and credit. Do not rewrite author identity.

## Main branch and protection

- `main` is the single stable source of truth.
- Never push directly to `main`, never force-push and never run destructive resets.
- All changes enter `main` through a pull request.
- The active ruleset **Main Protection** on the default branch requires:
  - a pull request before merging (0 required approvals temporarily, conversation resolution
    required, squash merge only),
  - linear history,
  - blocked force pushes and blocked branch deletion,
  - required status checks: `test (3.9, ubuntu-22.04)`, `test (3.10)`, `test (3.11)`,
    `test (3.12)`, `test (3.13)` from the `CI` workflow,
  - no bypass actors, including admins.
- Classic branch protection on `main` stays in place as a second layer with the same checks.
- Never add a required status check unless the named workflow job has run successfully.
- Merges are squash merges. Automatic head-branch deletion after merge is enabled.

## Branch naming

Create one branch per task:

| Prefix | Use for |
| --- | --- |
| `main` | Stable branch; never commit to it directly |
| `feat/description` | New features |
| `fix/description` | Bug fixes |
| `qa/description` | QA, security and regression test work |
| `docs/description` | Documentation |
| `ci/description` | CI and build tooling |
| `release/version` | Release preparation (for example `release/v0.1.0-alpha.1`) |

Use short lowercase descriptions with hyphens. Delete your own task branch after its PR is merged.
Do not delete other agents' or contributors' branches.

## Workflow for every change

1. Claim the issue by commenting on it and wait for the maintainer to assign it. One issue per
   contributor where possible.
2. Create a branch from the latest `main` using the naming table above.
3. Make small, focused commits with a clear message that says what changed and why. Use a
   conventional prefix such as `fix:`, `feat:`, `test:`, `docs:` or `ci:`.
4. Add or update tests for behaviour changes. Run the checks before you open the PR.
5. Open a pull request against `main`, link the issue (`Fixes #123`), and describe what changed
   and how you tested it. Fill out the PR template.
6. Wait for required CI checks and independent QA.
7. The maintainer merges with a squash merge after all checks pass and all review conversations
   are resolved. Contributor credit is kept in the squashed commit message.

## Testing requirements

- Run the unit tests for any code change:

  ```bash
  python -m unittest discover -s tests -v
  ```

- If you change dashboard JavaScript, also run:

  ```bash
  node --check streamkit/web/app.js
  ```

- If you add or move files in `streamkit/web/` or change packaging, build a wheel and check that
  the files are inside it.
- CI runs the test suite on Ubuntu with Python 3.9 to 3.13. Windows CI is proposed in PR #24;
  do not add it as a required check until it is merged and passing.
- Add a regression test for every bug fix. The test should fail before the fix.
- Never use real stream keys, hostnames or other secrets in tests, logs, screenshots or issues.

## Independent QA requirements

- Every pull request needs independent verification, not only a claim that it works.
- The reviewer (Freebuff 1 for QA/security work or Freebuff 2 for routine merges) reads the full
  diff and runs the relevant checks locally or confirms the CI run on the exact commit.
- Do not merge an AI-authored change only because another AI says the tests pass.
- For QA/security fixes, Freebuff 1 verifies the fix against the original failure or a
  reproducible test case whenever possible.
- All review comments and concerns must be resolved before merge. If a concern is out of scope,
  open a follow-up issue instead of ignoring it.

## Contributor assignment and recognition

- Comment on an issue before you start. The maintainer assigns the issue to the claimant so
  nobody does the same work twice.
- Check open pull requests and recent comments first. If the issue is already taken, pick another
  issue or offer to help.
- Maintainers reserve meaningful, well-scoped tasks for external contributors. Use labels
  `good first issue`, `help wanted`, `bug`, `enhancement`, `documentation`, `testing`, `dashboard`,
  `ingest`, `presets`, `accessibility` and `python` as appropriate.
- Do not use mass mentions or recruitment spam.
- Give contributors credit in the README contributors list and in release notes. Keep their
  authorship in squash commits and add `Co-authored-by:` trailers when several people worked on
  one change.

## Branch cleanup policy

- Head branches in this repository are deleted automatically after a successful PR merge.
- Never delete branches that contain unmerged work, active contributor branches, fork branches,
  or release tags. The maintainer reviews stale branches and asks the owner before deleting.
- Contributors delete their own fork branches after merge.
- The maintainer checks branch status before closing or cleaning up abandoned work.

## Release procedures

- The version is stored once in `streamkit/__init__.py` as `streamkit.__version__`.
- Tags use `v0.1.0-alpha.N` (or beta/rc); `scripts/release/release_meta.py` maps them to Python
  versions such as `0.1.0aN`.
- Release notes live in `docs/releases/<tag>.md`. A release PR updates the version, changelog and
  notes and must pass CI.
- Tags must point to commits on `main`. Do not move or delete existing tags or published releases.
- `.github/workflows/release.yml` builds the downloads, verifies them, and creates a **draft**
  prerelease. Publishing a release is an owner decision.
- Before tagging, run the full test suite and the release smoke tests. Document known limitations
  and checksums.

## Security

- Report security problems privately as described in `SECURITY.md`; do not open a public issue
  with an exploit or a real stream key.
- Keep the dashboard local by default. Do not weaken the shutdown CSRF token or expose secrets in
  logs, error messages, tests or URLs.
