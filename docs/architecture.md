# Architecture

Streamkit has one core package, a CLI, a web UI, and two optional extras. This page maps the modules so new contributors can find the right file quickly.

```mermaid
flowchart TD
    User[User] --> CLI[streamkit/cli.py]
    User --> Web[streamkit/web.py<br/>web UI]
    CLI --> Config[streamkit/config.py]
    Web --> Config
    CLI --> Pipeline[streamkit/pipeline.py]
    Web --> Pipeline
    Pipeline --> Sources[streamkit/sources.py<br/>playlist sources]
    Pipeline --> Filter[streamkit/filter.py<br/>filtering]
    Pipeline --> Export[streamkit/export.py<br/>exporters]
    Sources --> Upstream[Upstream playlists]
    Export --> Output[Exported playlist files]
    CLI -. optional .-> EPG[streamkit/epg.py<br/>EPG extra]
    Web -. optional .-> EPG
    CLI -. optional .-> Logos[streamkit/logos.py<br/>logos extra]
    Web -. optional .-> Logos
```

## Module map

| Module | Responsibility |
| --- | --- |
| `streamkit/cli.py` | Command line entry point. Parses arguments and runs the pipeline. |
| `streamkit/web.py` | Web UI. Serves the browser interface and calls the same pipeline. |
| `streamkit/config.py` | Loads and validates configuration used by both entry points. |
| `streamkit/pipeline.py` | Coordinates a run: load sources, filter entries, then export. |
| `streamkit/sources.py` | Fetches and parses upstream playlists. |
| `streamkit/filter.py` | Applies filtering rules to playlist entries. |
| `streamkit/export.py` | Writes the resulting playlist to the chosen export format. |
| `streamkit/epg.py` | Optional EPG extra. Adds programme guide data when installed. |
| `streamkit/logos.py` | Optional logos extra. Adds channel logos when installed. |

## How a run flows

1. The CLI or the web UI loads configuration through `config.py`.
2. `pipeline.py` asks `sources.py` for the upstream playlist entries.
3. `filter.py` removes entries that do not match the configured rules.
4. If the EPG or logos extras are installed, they enrich the remaining entries.
5. `export.py` writes the final playlist.

## Where to make changes

- New command line options: `cli.py`, with configuration in `config.py`.
- Web UI behaviour: `web.py`.
- Parsing a new upstream format: `sources.py`.
- New filtering rules: `filter.py`.
- New output formats: `export.py`.
- Programme guide or logo handling: `epg.py` or `logos.py`, keeping them optional.
