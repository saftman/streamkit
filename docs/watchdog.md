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
