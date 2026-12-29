# Watchdog heartbeat reference

The `watchdog` CLI reads synthetic heartbeat records from stdin and prints
BRB (be-right-back) action names. These decisions can feed a separate OBS
integration. With the optional silence timer, the watchdog also reacts
while waiting for input.

## Input records

Each nonblank line has two whitespace-separated fields:

```text
<unix_seconds> <ok|fail>
```

Use finite numeric timestamps in seconds (fractional seconds are accepted).
Timestamps must be nondecreasing; the same timestamp is allowed. Real
heartbeat input may use Unix seconds, but only elapsed time between input
records matters here. The small numbers in these examples are fictional
timestamps for deterministic tests. Status is case-insensitive:

| Healthy | Unhealthy |
| --- | --- |
| `ok`, `1`, `true` | `fail`, `0`, `false` |

Blank lines are skipped. The watchdog starts `live`.
`--drop-after` defaults to 5 seconds and `--recover-after` defaults to 3 seconds.
The optional `--silence-timeout SECONDS` sets an arrival deadline after
each heartbeat. All delays must be finite and positive.

## Normal, drop and recovery

Run each example separately from the repository root in a shell supporting
`printf`.

### Normal

```sh
printf '0 ok\n1 true\n2 1\n' | python -m streamkit watchdog
```

Expected stdout: empty (no action). Exit 0.

### Drop

```sh
printf '0 ok\n6 fail\n10 fail\n11 fail\n12 fail\n' | python -m streamkit watchdog --drop-after 5
```

Expected stdout:

```text
show_brb
```

The first failure at timestamp 6 starts the down timer. At 10, only four
seconds have passed. At 11, five seconds have elapsed, so the watchdog
prints `show_brb` once. Repeated failed records while in BRB do not repeat
the action. Exit 0.

### Recovery

```sh
printf '0 ok\n6 fail\n11 fail\n12 ok\n14 ok\n15 ok\n16 ok\n' | python -m streamkit watchdog --drop-after 5 --recover-after 3
```

Expected stdout:

```text
show_brb
hide_brb
```

The first healthy record after BRB at 12 starts the recovery timer; the
record at 15 completes three healthy seconds and prints `hide_brb` once.
A new failure during recovery resets the healthy interval; a healthy record
before a completed drop resets the down interval. By default the state
machine advances only when input arrives. Exit 0.

## Detect a silent producer

Use the timeout with a live pipe whose producer can stall while keeping
its output open.

```sh
{ printf '1000 ok\n'; sleep 2; printf '1001 ok\n1004 ok\n'; } |
  python -m streamkit watchdog --silence-timeout 1 --recover-after 3
```

This prints `show_brb` once after one real second without a heartbeat.
The two healthy records then complete the recovery interval using their
input timestamps and print `hide_brb`. Repeat silence during recovery
restarts the healthy interval.

The timer starts with the first valid heartbeat. Blank lines leave the
deadline in place. End of input exits without adding an action. Leave
the timeout unset for timestamp-driven log replay. Apps using the Python
API can set `silence_timeout_s`, pass `arrival_time` to `update` and call
`check_silence` with that same clock.

## Invalid input

```sh
printf '0 maybe\n' | python -m streamkit watchdog
printf 'NaN ok\n' | python -m streamkit watchdog
printf '2 ok\n1 fail\n' | python -m streamkit watchdog
printf '0 ok\n0 fail\n5 fail\n6 maybe\n' | python -m streamkit watchdog
```

All four commands exit 2. The first three have empty stdout and respectively
these stderr lines:

```text
error: line 1: invalid status 'maybe'
error: line 1: invalid timestamp 'NaN'
error: timestamps must not go backwards
```

The final command writes `show_brb` to stdout before it reaches the invalid
fourth line; stderr is `error: line 4: invalid status 'maybe'`. A bad later
record does not retract earlier actions. Always check the producer's exit
status rather than assuming partial output means success.

See [exit codes and output](ingest-urls.md#exit-codes-and-output) for the
other offline commands.

## JSON Lines heartbeats

Use `--heartbeats FILE` to replay recorded heartbeat logs as JSON Lines, or
`--heartbeats -` to read them from stdin. This mode always expects JSON
Lines, not the two-column text format above. Replay uses the recorded
timestamps and ignores how fast the file is read; `--silence-timeout` is for
live input only and is rejected with `--heartbeats`.

Each nonblank line is one JSON object:

```json
{"timestamp": 0, "ok": true, "label": "start", "source": "phone"}
{"timestamp": 6, "ok": false, "source": "phone"}
{"timestamp": 11, "ok": false}
{"timestamp": 12, "ok": true}
{"timestamp": 15, "ok": true}
```

`timestamp` is a finite number (not a boolean), and `ok` is a JSON boolean.
Optional `label` and `source` must be strings and are copied to events and
downtimes. Unknown fields are rejected. Timestamps must be nondecreasing;
same timestamps are allowed. Errors include the line number and field name
without echoing the line contents, and exit 2. Blank lines are skipped.

## JSON output and run summary

Add `--json` to either text-like replay (`--heartbeats FILE`) or stdin text
input. Instead of action lines, stdout is one JSON object with `events` and
`summary`:

```sh
python -m streamkit watchdog --heartbeats heartbeats.jsonl --drop-after 5 --recover-after 3 --json
```

```json
{
  "events": [
    {"action": "show_brb", "timestamp": 11.0, "line": 3, "label": null, "source": null},
    {"action": "hide_brb", "timestamp": 15.0, "line": 5, "label": null, "source": null}
  ],
  "summary": {
    "total_samples": 5,
    "up_count": 3,
    "down_count": 2,
    "transitions": 2,
    "first_timestamp": 0.0,
    "last_timestamp": 15.0,
    "downtimes": [
      {"start": 6.0, "end": 12.0, "duration_s": 6.0, "ongoing": false, "label": null, "source": null}
    ]
  }
}
```

- `events` lists each emitted `show_brb` or `hide_brb` action with its input
  timestamp, line number and optional label/source. Silence-triggered actions
  in live mode have `timestamp: null` and `line: null`; `label` and `source`
  are `null` for text input.
- `summary.total_samples`, `up_count` and `down_count` count nonblank samples.
- `summary.transitions` counts changes between healthy and unhealthy samples
  in consecutive samples (both directions).
- `first_timestamp` and `last_timestamp` are `null` for empty input.
- `downtimes` contains each contiguous unhealthy run. A run starts at the
  first unhealthy sample; when a healthy sample follows, `end` is that healthy
  sample's timestamp and `duration_s` is `end - start`. A run still open at end
  of input has `end: null`, `duration_s: null` and `ongoing: true`. Label and
  source come from the first sample of the run.

With `--json`, invalid input exits 2 with empty stdout. Without `--json`,
behavior and output of the existing text commands are unchanged; a late error
still leaves earlier action lines on stdout.
