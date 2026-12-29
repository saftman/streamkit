# Hello example plugin

This folder is a minimal trusted local StreamKit plugin. It contains a
`plugin.json` manifest and a `plugin.py` entry file whose `register(api)` hook
registers one read-only tool metadata entry. It does not use the network,
environment variables or files.

Try it without changing your own plugin folder:

```sh
python -m streamkit plugins list --dir examples/plugins
```

To install it, copy the `hello` folder into your plugin directory
(`~/.streamkit/plugins` by default, or `$STREAMKIT_PLUGINS_DIR` on POSIX;
set `STREAMKIT_PLUGINS_DIR` in PowerShell on Windows), then run:

```sh
python -m streamkit plugins list
```

Plugins are local Python code and run with your user permissions. Only install
plugins you trust. See [the plugin guide](../../../docs/PLUGINS.md).
