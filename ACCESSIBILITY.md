# Accessibility guide

StreamKit includes a local web dashboard, command line helpers and BRB scene collections for IRL streaming. This guide lists checks for contributors who change the dashboard, generated scenes or status output.

## Dashboard

- Make ingest status, bitrate, dropped frames and watchdog state available as text, not only as colour or charts.
- Give every control a visible label and keep error messages next to the field or action that caused them.
- Ensure scene switching, preset selection and copy actions work with a keyboard.
- Keep a visible focus indicator and return focus after dialogs close.
- Announce stream drops, recovery and failed OBS connections without moving focus unexpectedly.
- Do not hide essential status behind hover text.

## Secrets and safety

- Keep stream keys and obs-websocket passwords masked by default.
- Warn before revealing or copying a secret, and make the warning readable by assistive technology.
- Do not put secrets into accessible names, page titles, notifications or copied diagnostic text.

## BRB scenes and overlays

- Use plain language for break, reconnecting and offline states.
- Check text contrast against moving video and busy backgrounds. A solid panel behind text is safer than text alone.
- Respect reduced motion preferences where the scene format allows it.
- Avoid flashing content and rapid full screen changes.
- Keep important messages on screen long enough to read at a glance.

## Command line output

- Use clear status words such as `ok`, `warning` and `error` instead of colour alone.
- Keep tables readable when output is copied into a plain text log.
- Put the most important failure reason near the start of the message.

## Testing checklist

1. Use the dashboard with only a keyboard.
2. Read the dashboard with a screen reader during a simulated stream drop.
3. Test at 200 percent browser zoom and on a narrow screen.
4. Check BRB text over bright and dark video.
5. Confirm masked secrets stay masked in screenshots, logs and copied diagnostics.
