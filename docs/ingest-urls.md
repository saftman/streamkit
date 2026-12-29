# Ingest URL reference

From the repository root, use `python -m streamkit` (or the installed
`streamkit` console command). All examples below use fictional hosts and keys.
`parse` and `mask` are offline URL operations; neither contacts a host,
authenticates, starts an encoder or verifies that a relay accepts the input.

## Schemes and defaults

| Scheme | Default port when omitted | Target in the parsed result |
| --- | ---: | --- |
| `rtmp` | 1935 | Path without leading slashes |
| `rtmps` | 443 | Path without leading slashes |
| `srt` | 6000 | `streamid` query value, or an empty string |
| `srtla` | 5000 | `streamid` query value, or an empty string |

An explicit port must be in 1–65535. A host is required. These defaults
belong to the URL parser, not the generated relay configuration. Support
for parsing a scheme does not mean StreamKit can receive that protocol.
See the [connection troubleshooting guide](guides/troubleshooting.md) for
relay-specific limitations.

RTMP(S) requires a nonempty path. Normally this is `app/stream-key`, but
the parser does not require two path segments or check that a key exists.
RTMP(S) returns `null` for `mode` and `latency_ms`.

## SRT and SRTLA parameters

| Query key | Parser behavior |
| --- | --- |
| `mode` | `caller` (default), `listener` or `rendezvous`; value is case-insensitive |
| `latency` | Non-negative whole-number milliseconds, including 0; missing/empty gives `null` |
| `streamid` | Decoded text, including an empty value; becomes `target` |
| `passphrase`, `key`, `token` | Not validated or returned by `parse`; masked by `mask` |

Parameter names for `parse` are case-sensitive. Repeating any recognized SRT/SRTLA
parameter (`mode`, `latency`, `streamid`, `passphrase`, `key`, `token`) is
rejected as ambiguous. Repeated or single unknown parameters are ignored by
`parse` and preserved by `mask`. Negative, fractional, non-finite and other
non-integer latency values are rejected without echoing the value. Other query
parameters are not validated by `parse`. These are shape checks, not SRT
connection or passphrase validation. RTMP(S) query strings are not interpreted
by `parse`; `mask` still masks secret query keys there.

## Synthetic parse examples

Each command prints a JSON object with `scheme`, `host`, `port`, `target`,
`mode` and `latency_ms`. This first example shows every field:

```sh
python -m streamkit parse 'rtmp://live.example.com/app/fake-demo'
```

```json
{
  "scheme": "rtmp",
  "host": "live.example.com",
  "port": 1935,
  "target": "app/fake-demo",
  "mode": null,
  "latency_ms": null
}
```

Run the following additional examples individually from the root. The table
gives the expected fields; all use the same six JSON keys above.

```sh
python -m streamkit parse 'rtmps://live.example.com:8443/app/fake-demo'
python -m streamkit parse 'rtmps://live.example.com/app/fake-demo'
python -m streamkit parse 'srt://relay.example.com?streamid=publish%3Alive%2Fdemo&latency=150'
python -m streamkit parse 'srt://relay.example.com:8890?mode=listener&latency=0&streamid=demo-1234'
python -m streamkit parse 'srt://relay.example.com?mode=RENDEZVOUS&latency='
python -m streamkit parse 'srtla://gateway.example.com?streamid=demo-1234&latency=200'
python -m streamkit parse 'srtla://gateway.example.com:5050?mode=caller&passphrase=fake-pass'
```

| Example | Scheme | Host | Port | Target | Mode | Latency (ms) |
| --- | --- | --- | ---: | --- | --- | ---: |
| Explicit RTMPS port | rtmps | live.example.com | 8443 | `app/fake-demo` | null | null |
| Default RTMPS port | rtmps | live.example.com | 443 | `app/fake-demo` | null | null |
| SRT caller | srt | relay.example.com | 6000 | `publish:live/demo` | caller | 150 |
| SRT listener | srt | relay.example.com | 8890 | `demo-1234` | listener | 0 |
| SRT rendezvous | srt | relay.example.com | 6000 | `""` | rendezvous | null |
| SRTLA default | srtla | gateway.example.com | 5000 | `demo-1234` | caller | 200 |
| SRTLA explicit port | srtla | gateway.example.com | 5050 | `""` | caller | null |

`""` means the empty JSON string. `parse` prints unmasked targets: do not
publish these outputs with real URLs.

## Masking before sharing

Use `python -m streamkit parse --mask "rtmp://example.org/live/sample-key"`
for structured JSON with a masked target. Invalid URLs give a generic error
in this mode. `streamkit mask` provides masked URL output.
Check the host, application name and visible suffix before sharing anything.

`mask` first validates the URL using the same parser. It keeps the last four
characters of a secret longer than four characters; values of four or fewer
characters become all stars. Empty values remain empty.

| Part | What `mask` does |
| --- | --- |
| RTMP(S) path | Keeps the first segment and masks everything after it; a single segment is entirely treated as the secret |
| SRT/SRTLA path | Left as-is |
| Query in every supported scheme | Masks values for `streamid`, `passphrase`, `key`, `token` (key matching is case-insensitive) |
| URL credentials | Keeps username and masks password in `user:password@`; masks username-only credentials |
| Host, port, other query keys/values | Retained; query is re-encoded, including stars as `%2A` |
| Fragment | Removed |

```sh
python -m streamkit mask 'rtmp://live.example.com/app/fake-demo'
python -m streamkit mask 'rtmps://viewer:fake-pass@live.example.com/app/fake-demo?token=tiny'
python -m streamkit mask 'srt://relay.example.com?streamid=demo-1234&passphrase=fake-pass&mode=caller'
python -m streamkit mask 'srtla://demo@gateway.example.com?key=abcd&token=fake-demo'
```

Expected stdout (one line per command):

```text
rtmp://live.example.com/app/*****demo
rtmps://viewer:*****pass@live.example.com/app/*****demo?token=%2A%2A%2A%2A
srt://relay.example.com?streamid=%2A%2A%2A%2A%2A1234&passphrase=%2A%2A%2A%2A%2Apass&mode=caller
srtla://****@gateway.example.com?key=%2A%2A%2A%2A&token=%2A%2A%2A%2A%2Ademo
```

Masking is partial redaction, not anonymization: hosts, usernames, unknown
query keys/values, and some secret suffixes remain visible. Review output
before sharing. Invalid inputs can produce diagnostics containing the supplied
value, so do not share raw error messages from real credentials either.

## Validation errors

Run each failing command separately; all exit 2, print no stdout and emit
the corresponding line on stderr:

```sh
python -m streamkit parse 'http://live.example.com/app/fake-demo'
python -m streamkit parse 'rtmp:///app/fake-demo'
python -m streamkit parse 'rtmp://live.example.com'
python -m streamkit parse 'srt://relay.example.com:0'
python -m streamkit parse 'srt://relay.example.com?mode=unknown'
python -m streamkit parse 'srt://relay.example.com?latency=fast'
python -m streamkit parse 'srt://relay.example.com?latency=-1'
python -m streamkit parse 'srt://relay.example.com?streamid=a&streamid=b'
```

```text
error: unsupported ingest scheme: http
error: ingest URL has no host
error: rtmp ingest URL needs an app/stream-key path
error: port out of range: 0
error: invalid SRT mode (expected caller, listener or rendezvous)
error: latency must be a whole number of milliseconds
error: latency must not be negative
error: duplicate SRT query parameter: streamid
```

Other malformed URL errors can come from Python's URL parser. A successful
parse is not proof of authentication, connectivity or encoder compatibility.

## Exit codes and output

For `parse`, `mask`, [presets](presets.md) and [watchdog](watchdog.md),
exit 0 means the command ran successfully and exit 2 means invalid input
or another caught value/file error. Argument-parser errors also exit 2;
their usage diagnostics are not necessarily prefixed with `error:`.
Successful `parse` and `presets` print JSON, `mask` prints a URL, and
`watchdog` prints action lines, not JSON. Caught command errors print
`error: ...` on stderr; a late watchdog error can follow earlier actions.
Other commands have their own status contracts, for example setup verification
can exit 1 when a check fails.
