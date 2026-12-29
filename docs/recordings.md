# Recordings organizer

`streamkit recordings organize` sorts local video recordings into a templated
folder structure. It is offline, uses only the Python standard library and
never uploads or deletes recordings.

## Command

```sh
# Dry run (default): print the plan, change nothing
python -m streamkit recordings organize D:\Recordings --dest D:\VODs

# Move files after reviewing the plan
python -m streamkit recordings organize D:\Recordings --dest D:\VODs --apply

# Machine-readable plan and summary
python -m streamkit recordings organize D:\Recordings --dest D:\VODs --apply --json
```

| Argument | Meaning |
| --- | --- |
| `SOURCE` | Folder to scan. Only its direct children are scanned, not subfolders. |
| `--dest DEST` | Destination root folder. It is created only when files are actually moved. |
| `--template TEMPLATE` | Relative destination template. Default: `{date}/{stem}{ext}`. |
| `--date-pattern REGEX` | Optional regex searched in the filename. It must define named groups `year`, `month` and `day`. If a filename does not match, the file modification time is used. |
| `--apply` | Move planned files. Without this flag the command is a dry run. |
| `--json` | Print one JSON object instead of the human-readable plan. |

Supported extensions are `.mkv`, `.mp4`, `.flv`, `.mov` and `.ts`, matched
case-insensitively. Destination extensions are lowercased. Only top-level
regular files are considered; symlinks are skipped and never followed.

## Template tokens

Both `/` and `\` separate folders in a template. Templates must be relative:
absolute paths, drive prefixes, empty segments, `.` and `..` are rejected
before scanning. Unknown tokens and format specs/conversions are also
rejected.

| Token | Example | Source |
| --- | --- | --- |
| `{date}` | `2026-03-05` | Chosen date (filename pattern or modification time) |
| `{year}` | `2026` | Chosen date |
| `{month}` | `03` | Chosen date |
| `{day}` | `05` | Chosen date |
| `{time}` | `14-30-05` | Modification time of day, local time |
| `{stem}` | `Session A` | Original filename without extension |
| `{ext}` | `.mkv` | Lowercase extension, including the leading dot |

Example: `--template "{year}/{month}/{day}/{time}_{stem}{ext}"`.

Each rendered path segment is sanitized for cross-platform use: characters
that are invalid on Windows (`< > : " | ? *` and control characters) become
`_`, trailing spaces and dots are removed, and reserved device names such as
`CON` or `COM1` get a leading `_`. Changes can create duplicate targets;
those are reported as conflicts and never overwrite a file.

## Date pattern fallback

```sh
python -m streamkit recordings organize ./incoming --dest ./organized \
  --date-pattern "(?P<year>\d{4})-(?P<month>\d{2})-(?P<day>\d{2})"
```

The regex is searched in the full filename. A matching valid date supplies
`{date}`, `{year}`, `{month}` and `{day}` while `{time}` still comes from the
modification time. A match with impossible calendar values marks that entry
as an error; a filename without a match falls back to modification time.
Dates are interpreted in local time.

## Safety behavior

- **Dry run is the default.** Without `--apply`, no destination folder is
  created and no file is touched.
- **No overwrites.** Existing destination files, symlinks and duplicate
  planned destinations are skipped as conflicts with a clear reason. Moves on
  the same filesystem use `rename`; cross-device moves copy to a new file
  opened exclusively (`xb`) and remove the source only after the copy and
  metadata copy succeed. A failed copy removes the partial destination and
  leaves the source in place. Files are never deleted except as the source
  side of a completed move.
- **Same-folder moves are skipped.** If a target's parent folder is the same
  as the source folder, the entry is skipped with reason `same folder`. This
  avoids pointless in-place renames and overwrites. Using the default template
  with `--dest` equal to the source folder still creates date subfolders.
- **Fatal planning errors abort apply.** If any entry has a planning error
  (unreadable metadata, invalid filename date, invalid rendered destination),
  `--apply` moves nothing and reports `aborted: true`.
- **Exit codes.** `0` means no errors and no conflicts (skips such as same
  folder are allowed); `1` means conflicts or errors, or an aborted apply; `2`
  means invalid arguments, missing source, non-folder source/destination or
  invalid template/date pattern. In JSON mode, invalid arguments exit `2`
  with empty stdout; plan results (including conflicts/errors) still print
  JSON to stdout.

## JSON output

The JSON object contains `source`, `destination`, `template`,
`date_pattern`, `apply`, `dry_run`, `aborted`, `ok`, `files` and `summary`.
Each `files` entry has `source`, `destination` (or `null` for skipped
symlinks/errors), `status` (`planned`, `moved`, `skipped`, `conflict` or
`error`), `reason` (or `null`) and `date_source` (`mtime`, `filename` or
`null`). `summary` counts `total`, `planned`, `moved`, `skipped`, `conflicts`
and `errors`. `ok` is true when there are no errors, no conflicts and the run
was not aborted. `planned` counts entries that would move in a dry run and
entries that were moved in an apply run.

## Limitations

- Scanning is not recursive and does not parse media metadata.
- The organizer only copies/moves files; it does not rename inside the same
  folder, transcode, upload or integrate with the dashboard.
