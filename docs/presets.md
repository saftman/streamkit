# Bitrate preset reference

Run these offline examples from the repository root with `python -m streamkit`.
Presets return suggested integer bitrate targets, not measured bandwidth or
encoder configuration. They are general encoder targets, not platform
guarantees; some services do not accept every resolution or frame rate. They do
not open a connection or control an encoder. All presets include 160 kbps of
audio in their total.

## Built-in presets

| Name | Width × height | FPS | Video (kbps) | Audio (kbps) | Total (kbps) |
| --- | --- | ---: | ---: | ---: | ---: |
| `720p30` | 1280 × 720 | 30 | 3500 | 160 | 3660 |
| `720p60` | 1280 × 720 | 60 | 5000 | 160 | 5160 |
| `900p30` | 1600 × 900 | 30 | 4500 | 160 | 4660 |
| `1080p30` | 1920 × 1080 | 30 | 5000 | 160 | 5160 |
| `1080p60` | 1920 × 1080 | 60 | 7000 | 160 | 7160 |
| `1080p120` | 1920 × 1080 | 120 | 12000 | 160 | 12160 |
| `1440p30` | 2560 × 1440 | 30 | 8000 | 160 | 8160 |
| `1440p60` | 2560 × 1440 | 60 | 12000 | 160 | 12160 |
| `2160p60` | 3840 × 2160 | 60 | 24000 | 160 | 24160 |
| `1080p30-portrait` | 1080 × 1920 | 30 | 4500 | 160 | 4660 |
| `1080p60-portrait` | 1080 × 1920 | 60 | 6500 | 160 | 6660 |
| `1080p30-square` | 1080 × 1080 | 30 | 4000 | 160 | 4160 |
| `1080p60-square` | 1080 × 1080 | 60 | 6000 | 160 | 6160 |

The landscape command selects the first table row that covers both the
requested height and frame rate. If no row covers both, it returns the
last landscape row (2160p60); it does not reject or invent a larger preset.
Choose `--portrait` for vertical video or `--square` for 1080 × 1080 video:
the FPS chooses 30 when at most 30, otherwise 60. Both positional integers
are required by the CLI even in portrait or square mode; the height argument
does not affect portrait or square selection. Landscape height and FPS, and
portrait or square FPS, must be positive.

Try each built-in row:

```sh
python -m streamkit presets 720 30
python -m streamkit presets 720 60
python -m streamkit presets 900 30
python -m streamkit presets 1080 30
python -m streamkit presets 1080 60
python -m streamkit presets 1080 120
python -m streamkit presets 1440 30
python -m streamkit presets 1440 60
python -m streamkit presets 2160 60
python -m streamkit presets 1920 30 --portrait
python -m streamkit presets 1920 60 --portrait
python -m streamkit presets 1080 30 --square
python -m streamkit presets 1080 60 --square
```

Each prints JSON with `name`, `width`, `height`, `fps`, `video_kbps`,
`audio_kbps`, `total_kbps` matching the corresponding row, and an empty
`warnings` list when no ceiling is supplied. For example, the 1080p60
command with a ceiling of 7500 kbps shows a warning:

```sh
python -m streamkit presets 1080 60 --max-kbps 7500
```

```json
{
  "name": "1080p60",
  "width": 1920,
  "height": 1080,
  "fps": 60,
  "video_kbps": 7000,
  "audio_kbps": 160,
  "total_kbps": 7160,
  "warnings": [
    "7160 kbps leaves less than 10% headroom under the 7500 kbps ceiling"
  ]
}
```

## Ceiling warnings

`--max-kbps` is an optional positive integer ceiling on the audio-plus-video
total. It does not downscale or change the selected preset. The total is
compared with the ceiling first and then with 90% of the ceiling (10%
headroom). The headroom warning is emitted only above that 90% threshold;
the exceeds-ceiling warning takes precedence. These are warnings in JSON
and do not change the exit status from 0.

```sh
python -m streamkit presets 1080 60 --max-kbps 8000
python -m streamkit presets 1080 60 --max-kbps 7000
```

Both return the same 1080p60 fields above. The first has `warnings: []`;
the second has the exact single warning
`7160 kbps exceeds the 7000 kbps ceiling`.

Python callers can pass `headroom_percent` to
`streamkit.presets.check_ceiling()`. It accepts finite numbers from 1 to 100
inclusive and defaults to 10. Booleans, non-numbers, NaN, infinities and
values outside that range raise `ValueError`. The CLI keeps the default 10%
headroom.

Invalid landscape dimensions or a nonpositive ceiling are errors, not
warnings. For example:

```sh
python -m streamkit presets 0 60
python -m streamkit presets 1080 60 --max-kbps 0
```

These exit 2 with empty stdout, and write respectively
`error: height and fps must be positive` and `error: max_kbps must be positive`
to stderr. See [exit codes and output](ingest-urls.md#exit-codes-and-output).

## User-defined JSON preset profiles

Use a local JSON profiles file to list repeatable custom encoder targets next to
the built-ins:

```sh
python -m streamkit presets --profiles docs/examples/preset-profiles.json
```

The file must contain a JSON object with a `presets` array and no other
top-level fields:

```json
{
  "presets": [
    {
      "name": "venue-900p48",
      "width": 1600,
      "height": 900,
      "fps": 48,
      "bitrate_kbps": 4600,
      "min_bitrate_kbps": 3600,
      "max_bitrate_kbps": 5200,
      "headroom_percent": 15
    }
  ]
}
```

Every entry requires `name`, `width`, `height`, `fps` and `bitrate_kbps`.
The optional fields are `min_bitrate_kbps`, `max_bitrate_kbps` and
`headroom_percent` (default 10). `bitrate_kbps` is the video target; listings
add 160 kbps of audio for `total_kbps`. Validation is strict and all-or-nothing:

- `name` is a non-empty string of at most 64 characters without leading or
trailing whitespace. It must not match a built-in name (including portrait and
square presets) or another custom name, ignoring case.
- `width` and `height` are integers from 1 to 16384; `fps` is an integer from 1
to 1000; bitrate fields are integers from 1 to 1000000. Booleans, floats and
strings are rejected.
- `min_bitrate_kbps` must not exceed `bitrate_kbps`; `max_bitrate_kbps` must not
be below it. `headroom_percent` is a finite number from 1 to 100.
- Unknown fields, missing fields, duplicate names, malformed JSON and missing
files raise a clear error naming the entry and field. The loader does not
echo other file contents and does not modify the built-in tables.

With `--profiles`, the CLI prints JSON with `profiles_path` and `presets`.
Entries contain a `source` value: `built-in` entries keep `video_kbps`,
`audio_kbps` and `total_kbps`; `custom` entries contain the profile fields plus
`total_kbps`. Without `--profiles`, `streamkit presets HEIGHT FPS` keeps its
existing output and behavior. `--profiles` cannot be combined with `height`,
`fps`, `--portrait`, `--square` or `--max-kbps`. Profiles are local and
non-secret; nothing is downloaded.

