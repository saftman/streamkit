# Local plugins

StreamKit supports a small, standard-library-only plugin discovery layer for
trusted local extensions. Version 1 lists plugins and exposes read-only tool
metadata through the `register(api)` hook. It does not download, install,
update or sandbox plugins.

## Trust model

Plugins are local Python code. When discovered, `plugin.py` is imported and its
`register(api)` function runs with the same permissions as the StreamKit
process. Only install plugins from sources you trust. Review the code before
adding a plugin. StreamKit never downloads plugins automatically, and the
`plugins list` command does not contact the network.

## Plugin directory

Plugins live in `~/.streamkit/plugins` by default. Override the directory with
the `STREAMKIT_PLUGINS_DIR` environment variable (for example
`STREAMKIT_PLUGINS_DIR=/path/to/plugins` on POSIX; use `$env:STREAMKIT_PLUGINS_DIR`
in PowerShell on Windows). `streamkit plugins list --dir PATH` overrides both
for one command. A missing directory is reported as an empty plugin list, not
an error.

Each plugin is a subfolder with this layout:

```text
my-plugin/
  plugin.json
  plugin.py
```

Folders without `plugin.json` are ignored.

## Manifest schema

`plugin.json` is a JSON object with strict, case-sensitive fields:

| Field | Required | Rules |
| --- | --- | --- |
| `name` | Yes | 1–64 characters: letters, digits, `.`, `_`, `-`; must start with a letter or digit |
| `version` | Yes | Non-empty string, at most 32 characters |
| `description` | Yes | Non-empty string, at most 300 characters |
| `api_version` | Yes | Integer `1`; other values are rejected |
| `author` | No | Non-empty string, at most 100 characters |
| `entry` | No | Relative path to a `.py` file inside the plugin folder; default `plugin.py` |

Unknown fields, missing required fields, wrong types, leading/trailing
whitespace in text fields, absolute or escaping `entry` paths, missing entry
files and malformed JSON make that plugin invalid. The error names the plugin
folder and manifest file, and stops at the first invalid field. Plugin names
are compared case-insensitively; a duplicate name is skipped and reports the
already loaded plugin path.

## Entry file and API

The entry file must define a callable `register(api)`. The API object is
versioned (`api.api_version == 1`) and currently provides one hook:

```python
def register(api):
    api.register_tool(
        "hello",
        "Hello plugin",
        "Example read-only tool registered by the sample plugin.",
    )
```

- `api.plugin_name` is the manifest name.
- `api.register_tool(tool_id, name, description)` registers read-only metadata.
  `tool_id` starts with a lowercase letter or digit and uses lowercase letters,
  digits, `.`, `_` or `-` (maximum 64 characters). `name` is at most 80
  characters and `description` at most 300 characters. Duplicate tool ids
  within one plugin are rejected.
- Plugins cannot register CLI commands in API version 1. Command registration
  and other capabilities are intentionally left for a future API version.

Import errors, missing or non-callable `register`, exceptions inside
`register(api)` and invalid tool metadata are caught. The plugin is marked
`invalid`, its partial tools are discarded, no traceback is printed, and other
plugins still load. `KeyboardInterrupt` is not swallowed.

## CLI

```sh
# Discover plugins in the default directory
python -m streamkit plugins list

# Use a specific directory or machine-readable output
python -m streamkit plugins list --dir examples/plugins
python -m streamkit plugins list --json
```

The default output is a table with `NAME`, `VERSION`, `STATUS` and
`PATH / ERROR`. Loaded plugins show `loaded`; invalid or duplicate plugins
show `invalid` with the error inline. `--json` returns an object with
`directory`, `api_version`, `loaded`, `skipped` and a `plugins` array. Each
plugin entry contains `name`, `version`, `description`, `api_version`,
`author`, `entry`, `path`, `manifest_path`, `status`, `error` and `tools`.
Invalid manifests have `null` metadata where it could not be read and an
empty `tools` list. Environment variables other than the configured directory
are never dumped.

Exit codes: `0` when the directory was read (even if some plugins were
skipped); `2` when the directory path is not a directory or cannot be read.

## Example plugin

[`examples/plugins/hello`](../examples/plugins/hello/README.md) contains a
minimal manifest and `plugin.py` that registers one read-only tool. Try it
without installing anything:

```sh
python -m streamkit plugins list --dir examples/plugins
```

## Limitations

- API version 1 only lists plugins and their read-only tool metadata. It does
  not add tools to the dashboard, execute plugin commands or provide a sandbox.
- Discovery scans only direct subfolders of the plugin directory; it is not
  recursive and has no hot reload. Restart the command or dashboard server
  after changing plugins.
- Broken plugins are skipped with an error; they do not crash StreamKit.
- Plugins run in the StreamKit process with full user permissions. There is
  no isolation boundary.

## Tests

`tests/test_plugins.py` uses temporary directories and covers valid loading,
the example plugin, manifest errors, duplicates, crashing plugins, directory
overrides and CLI outputs.
