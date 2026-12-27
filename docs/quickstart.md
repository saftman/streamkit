# Contributor quickstart

This guide gets a new contributor from clone to a small, reviewable pull request. StreamKit runs on Python 3.9+ with no runtime dependencies. You do not need OBS, MediaMTX, FFmpeg or Docker to run the unit tests or open the dashboard.

## 1. Pick an issue and claim it

1. Find an available [good first issue](https://github.com/saftman/streamkit/issues?q=is%3Aissue+is%3Aopen+no%3Aassignee+-label%3Aclaimed+-label%3Aneeds-assignment+label%3A%22good+first+issue%22) or [help wanted issue](https://github.com/saftman/streamkit/issues?q=is%3Aissue+is%3Aopen+no%3Aassignee+-label%3Aclaimed+-label%3Aneeds-assignment+label%3A%22help+wanted%22). Check recent comments and open pull requests first.
2. Comment with a short plan. You can also put `/claim` on its own line with your plan below it. A maintainer assigns the issue before you start so nobody duplicates work.
3. Wait for assignment, then create one branch from the latest `main`:
   `git checkout -b fix/short-description`.

Claims expire after 72 hours without progress unless you reply, ask for an extension, wait on maintainer feedback, or have an open/draft pull request linked. See [Claim expiry](../CONTRIBUTING.md#claim-expiry).

## 2. Set up the project

Fork the repository on GitHub, then clone your fork (or clone the main repository if you have write access).

### Windows (PowerShell)

```powershell
git clone https://github.com/YOUR-USERNAME/streamkit.git
cd streamkit
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
python -m unittest discover -s tests -v
```

If PowerShell blocks the activation script, run the virtualenv interpreter directly instead of changing system policy: `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`. If `py` is not installed, use `python` instead.

### Linux

```bash
git clone https://github.com/YOUR-USERNAME/streamkit.git
cd streamkit
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m unittest discover -s tests -v
```

If `python3 -m venv` is unavailable, install your distribution's `python3-venv` package (for example `sudo apt install python3-venv` on Debian/Ubuntu).

### macOS

```bash
git clone https://github.com/YOUR-USERNAME/streamkit.git
cd streamkit
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m unittest discover -s tests -v
```

Python 3.9 or newer is required. The `pip install -e .` step adds the `streamkit` command; without it, run `python -m streamkit` from the repository root.

## 3. Run the local dashboard demo

```bash
python -m streamkit dashboard --port 8765
```

Open <http://127.0.0.1:8765/>. The dashboard is usable without OBS or MediaMTX: pages that need live measurements show honest unavailable states and disabled controls. The First-run setup page stores demo settings in `~/.streamkit/`. To keep demo data separate, pass a temporary `--setup-path`, `--registry-path`, `--alert-path` and `--state-path`.

For a real measured local test stream, follow [Test a local stream](guides/local-test-stream.md). It needs FFmpeg and MediaMTX, uses a generated test pattern and a throwaway stream key, and needs no streaming account.

## 4. Run the checks

```bash
python -m unittest discover -s tests -v
node --check streamkit/web/app.js
node --check streamkit/web/connection-overlay.js
```

Node is optional and only needed for JavaScript syntax and UI fixture checks. The full Python suite runs offline; two optional MediaMTX/FFmpeg integration tests skip by default. To run the optional Chromium smoke test locally:

```bash
python -m pip install -r requirements-browser.txt
python -m playwright install chromium
python -m unittest discover -s tests/browser -v
```

The optional browser check starts a throwaway loopback server and does not contact external services.

## 5. Make a small change

1. Read the issue, the relevant source file and its tests. The [architecture overview](architecture.md) maps modules to responsibilities.
2. Keep one focused change on one branch. Add or update tests for behavior changes.
3. Update the README or guides when commands, options or behavior change.
4. Commit with a clear message, push your branch, and open a pull request against `main` with `Fixes #123` for a complete fix or `Refs #123` for partial work.
5. Fill in the pull request template with the checks you ran and anything you could not test. CI runs Python 3.9–3.13 on Ubuntu and Windows tests. First pull requests from forks may wait for a maintainer to approve the workflow run.

Read [CONTRIBUTING.md](../CONTRIBUTING.md) for branch names, code standards, the claim policy and review rules.

## 6. Troubleshooting

| Problem | Try this |
| --- | --- |
| `python` or `py` is not found | Try `py -3` on Windows, `python3` on Linux/macOS, or install Python 3.9+. |
| Activation script is blocked | Use `.venv\Scripts\python.exe` directly on Windows or `source .venv/bin/activate` in bash. |
| `streamkit` command is not found | Run `python -m pip install -e .` in the active virtualenv, or use `python -m streamkit`. |
| Dashboard port 8765 is in use | Pick another port with `--port 8766` and open the printed URL. |
| OBS or relay shows unavailable | Expected without a running OBS/MediaMTX endpoint. Check the [troubleshooting guide](guides/troubleshooting.md). |
| Browser smoke test is skipped | Install the optional browser requirements with the commands above. |
| Tests fail only on a specific OS | Note the OS, Python version and full output in the issue or pull request. |

More help: [Troubleshooting](../TROUBLESHOOTING.md), [Support](../SUPPORT.md), [Discussions](https://github.com/saftman/streamkit/discussions), and the [review guide](reviewing.md) if you want to review a pull request.

## Optional: Codespaces and Dev Container

The repository is a plain Python project, so a GitHub Codespace with a Python image works without extra setup. An optional [Dev Container config](../.devcontainer/devcontainer.json) is included for editors that support Dev Containers; it installs the project in editable mode and forwards port 8765. No container is required to contribute or run StreamKit.
