# Adding a CLI subcommand

StreamKit's command-line interface lives in [`streamkit/cli.py`](../streamkit/cli.py).
The installed console command is `streamkit`; from a source checkout, use
`python -m streamkit` from the repository root. The package's
[`__main__.py`](../streamkit/__main__.py) calls `cli.main()`. Running
`python -m streamkit.cli` does not dispatch a command on the current version.

This walkthrough uses a deliberately small, offline example based on
`presets`. It is an exercise, not a shipped subcommand. Work in a disposable
copy of the checkout or a scratch branch; do not include the example's code
changes in a documentation pull request.

## 1. Choose a command and register its arguments

Use a short, descriptive name that does not collide with an existing command.
Check `python -m streamkit --help` first. The existing `build_parser()` creates
one `argparse` parser and required subparsers with `dest="command"`.

In the scratch copy, inside `build_parser()` just after the existing
`presets` arguments, add:

```python
    p_preset_name = sub.add_parser("preset-name", help="show the recommended preset name")
    p_preset_name.add_argument("height", type=int)
    p_preset_name.add_argument("fps", type=int)
```

The positional arguments follow the existing `presets` convention. Argparse
rejects missing or non-integer arguments before dispatch. Use useful help
text and check `python -m streamkit preset-name --help`.

## 2. Implement a small handler and dispatch to it

Keep domain logic in the library and CLI formatting in the handler. The
existing [`recommend_preset()`](../streamkit/presets.py) already validates
positive height and fps; do not reproduce its logic. It is already imported
in `cli.py`, as is `json`.

In the scratch copy, add this function immediately before `main()`:

```python
def _run_preset_name(args: argparse.Namespace) -> int:
    preset = recommend_preset(args.height, args.fps)
    print(json.dumps({"name": preset.name}, indent=2))
    return 0
```

In `main()`, inside the existing `try` block, add this branch immediately
before the `elif args.command == "presets":` branch:

```python
        elif args.command == "preset-name":
            return _run_preset_name(args)
```

The parser alone does not run handlers. `main()` parses arguments and selects
a branch using `args.command`. Keep this branch inside the error-handling
block: the shared `except (ValueError, OSError)` prints `error: ...` to
stderr and returns exit 2. Do not swallow a validation error or return
success for rejected input.

From the root of the scratch copy, run:

```sh
python -m streamkit preset-name 1080 60
python -m streamkit preset-name 0 60
```

The first command exits 0 with JSON on stdout:

```json
{
  "name": "1080p60"
}
```

The second exits 2, writes no stdout and prints
`error: height and fps must be positive` to stderr. Missing or invalid
integer arguments also exit 2 via argparse, with its usage diagnostic.

## 3. Keep outputs stable and safe

Follow the neighboring command's contract: machine-readable output belongs on
stdout, diagnostics on stderr, and an exit code tells the caller whether the
operation succeeded. The existing preset ceiling warnings are data in JSON,
not failures. Other commands can have their own documented status (for
example, a failed setup verification returns 1); do not assign new meanings
to their exit codes. Keep existing JSON fields stable unless an agreed issue
requires a change.

Use invented input in examples and tests. Never print raw stream keys,
credentials, private configuration or unmasked ingest URLs in diagnostics or
JSON. For ingest URLs follow the existing masking helpers in
[`streamkit/ingest.py`](../streamkit/ingest.py); do not include the original
secret-bearing input in a new error message. This example takes only integers
and produces no network traffic or actual stream settings.

## 4. Add a focused test

The existing [`TestCli`](../tests/test_streamkit.py) helper runs
`sys.executable -m streamkit` in a subprocess, capturing stdout and stderr.
Add this method inside that class in the scratch copy:

```python
    def test_preset_name_example(self):
        good = self.run_cli("preset-name", "1080", "60")
        self.assertEqual(good.returncode, 0, good.stderr)
        self.assertEqual(json.loads(good.stdout), {"name": "1080p60"})
        self.assertEqual(good.stderr, "")

        bad = self.run_cli("preset-name", "0", "60")
        self.assertEqual(bad.returncode, 2)
        self.assertEqual(bad.stdout, "")
        self.assertIn("error: height and fps must be positive", bad.stderr)

        invalid = self.run_cli("preset-name", "not-an-int", "60")
        self.assertEqual(invalid.returncode, 2)
        self.assertEqual(invalid.stdout, "")
        self.assertIn("error:", invalid.stderr)
```

Run the focused module, then all the tests and the CI JavaScript syntax check
from the scratch copy's repository root:

```sh
python -m unittest discover -s tests -p 'test_streamkit.py' -v
python -m unittest discover -s tests -v
node --check streamkit/web/app.js
```

The example requires Python 3.9+ and no third-party runtime packages. Node is
needed only for the JavaScript syntax check. For a real command, include a
positive case, invalid input and any relevant edge cases. A new test should
fail before the implementation and pass after it. Keep tests offline and
deterministic; report opt-in integration skips separately. Do not commit the
scratch-only command or its test with this guide.

## 5. Understand the tool registry

[`streamkit/registry.py`](../streamkit/registry.py) provides metadata for
tool discovery, separately from argparse. `register_tool(name, module_path,
category, description)` returns a `ToolInfo`, and
`get_tool()`, `list_tools()` and `list_tools_by_category()` expose registered
metadata. Names must be non-empty and unique unless a caller explicitly
requests replacement with `overwrite=True`. The public `TOOL_REGISTRY` view
is read-only; use the registry functions rather than modifying that mapping.

Only register a command if it also represents a tool that should be
discoverable by registry consumers; not every CLI helper needs a tool entry.
Registration records metadata, not executable dispatch: it does not add an
argparse subparser, invoke a command, or dynamically import the module. The
scratch `preset-name` example needs no registry entry. For a real registry
addition, use a stable name and a clear description, and test metadata and
duplicate-name behavior independently of the CLI.

## Reviewer checklist

- [ ] The command name and help match the actual parser and dispatch.
- [ ] Positive and invalid-input cases exercise the real package entry point.
- [ ] JSON/stdout, error/stderr and exit-code behavior are tested.
- [ ] No raw stream keys, credentials or unmasked URLs appear in outputs or
      fixtures; no live services are needed for the test.
- [ ] Registry metadata is added only when needed and has separate tests.
- [ ] The README, help and release notes reflect real user-facing changes.
- [ ] Relevant checks from [CONTRIBUTING.md](../CONTRIBUTING.md) pass; any
      unavailable checks or opt-in skips are disclosed.
