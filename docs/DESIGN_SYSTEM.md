# Dashboard design system

This is a contributor guide for the dashboard in `streamkit/web/`. It documents
the existing token layer and component patterns so new rules stay consistent
with the compact, premium dark interface. It is not a claim that every page
has been redesigned, and it does not add a light theme. The dashboard keeps its
dark visual identity and has no build step, CDN links or runtime dependencies.

The source of truth for tokens is the `:root` block at the top of
[`streamkit/web/styles.css`](../streamkit/web/styles.css). Use tokens in new
rules instead of ad-hoc colors, spacing or shadows. Existing rules are migrated
only when the visual result stays identical.

## Color tokens

### Surfaces and borders

| Token | Value | Purpose |
| --- | --- | --- |
| `--bg` | `#0b0e12` | Page background and input wells |
| `--bg-deep` | `#07090c` | Sidebar and deepest chrome |
| `--surface` | `#121720` | Cards, dialogs, panels |
| `--surface-2` | `#18202b` | Secondary panels, inputs on cards, badges |
| `--surface-3` | `#1f2935` | Hover surfaces, skeletons, toasts |
| `--surface-hover` | `#1b2532` | Hover state for list rows and controls |
| `--border` | `#263140` | Default 1 px dividers and control borders |
| `--border-strong` | `#34445a` | Emphasized borders, dialog edges, dashed empty states |

### Text

| Token | Value | Purpose |
| --- | --- | --- |
| `--text` | `#e8eef5` | Primary text and headings |
| `--text-soft` | `#c3cedc` | Secondary text, labels on controls, body copy in dense areas |
| `--muted` | `#91a0b3` | Supporting labels, hints, status metadata |
| `--muted-dim` | `#6f7e91` | Placeholders and decorative secondary text only; verify contrast before using it for required information |

### Accent, status colors and on-colors

| Token | Value | Purpose |
| --- | --- | --- |
| `--accent` / `--accent-strong` | `#5b9dff` / `#3d84ec` | Primary actions, links, focus and selection |
| `--accent-soft` / `--accent-border` | `rgba(91, 157, 255, ...)` | Selected or informational backgrounds and borders |
| `--on-accent` | `#07111f` | Text and icons on solid accent buttons |
| `--success` / `--success-soft` / `--success-border` | `#35d07f` and alpha variants | Healthy, live, connected, completed |
| `--on-success` | `#052012` | Text and icons on solid success buttons |
| `--warning` / `--warning-soft` / `--warning-border` | `#f2b84b` and alpha variants | Degraded, reconnecting, attention needed |
| `--on-warning` | `#231805` | Text and icons on solid warning buttons |
| `--danger` / `--danger-soft` / `--danger-border` | `#ff6473` and alpha variants | Errors, offline, destructive actions |

Rules:

- Keep status accents restrained: use the soft background and border tokens
  with the matching solid color for badges, pills, alerts and banners. Do not
  introduce random accent colors or decorative gradients.
- Never communicate state by color alone. Pair every status color with text,
  an icon, or both (for example a `.badge` label or an `.icon` plus a reason).
- Aim for WCAG AA contrast (4.5:1 for normal text, 3:1 for large text and
  meaningful UI edges). Check text on `--accent`, `--success` and `--warning`
  against their `--on-*` tokens, and check `--muted-dim` before relying on it
  for essential content. The tokens are the palette; contrast still needs to be
  verified when a new combination is introduced.

## Typography

| Token | Size | Use |
| --- | --- | --- |
| `--text-xl` | 22 px | Page title (`.page-head h2`) |
| `--text-lg` | 15 px | Top bar page heading and prominent dialog headings |
| `--text-md` | 13.5 px | Default body text |
| `--text-base` | 12.5 px | Buttons, inputs, dense body and table text |
| `--text-sm` | 11.5 px | Hints, metadata, small supporting labels |
| `--text-xs` | 10.5 px | Badges, uppercase kickers, data labels and navigation group labels |

- Font family: `--font-sans` for UI text, `--font-mono` for keys, URLs,
  timestamps, command snippets and numeric identifiers.
- Headings use weights around 600–650 with tight tracking. Avoid heavy or
  decorative display type; the hierarchy comes from size, weight and spacing.
- Uppercase micro labels (`.kicker`, `.nav-label`, `.endpoint-label`,
  `.data-field dt`) use small sizes with wide letter spacing. Do not use
  uppercase for sentences or long labels.
- Long values and user-provided names must wrap or truncate safely
  (`overflow-wrap: anywhere` or ellipsis with a title/accessible name). Never
  let a long stream key or URL force horizontal page scrolling.

## Spacing, radii, shadows and motion

| Category | Tokens | Notes |
| --- | --- | --- |
| Spacing | `--space-1` 4 px, `--space-2` 8 px, `--space-3` 12 px, `--space-4` 16 px, `--space-5` 24 px, `--space-6` 32 px | Use 4/8/12/16 px for compact control gaps and padding; 24/32 px for page and section spacing |
| Radii | `--radius-sm` 4 px, `--radius-md` 6 px, `--radius-lg` 10 px | Controls and badges use small/medium radii; cards and dialogs use large. Pills use `99px`. Avoid oversized rounding on panels |
| Shadows | `--shadow-sm`, `--shadow-md`, `--shadow-lg` | Subtle elevation for cards, toasts and dialogs only |
| Fonts | `--font-sans`, `--font-mono` | No external font downloads |
| Motion | `--transition` (`140ms ease`) | Only for color, border, shadow and small transforms |
| Layout | `--sidebar-w` 236 px, `--topbar-h` 58 px, `--statusbar-h` 30 px | Shell layout variables |

Motion stays subtle: small fade/translate on page entry, toast entry, spinner
and pulse indicators. Do not add looping decorative animation. The global
`@media (prefers-reduced-motion: reduce)` rule collapses animation and
transition durations and disables smooth scrolling; do not bypass it.

## Components

Use the existing classes in `styles.css` as the starting point. Keep markup
semantic (native `button`, `input`, `select`, `textarea`, `dialog`, headings
in order) and attach behavior in `app.js`.

### Buttons

- Base: `.btn` with `.btn-primary` for the single main action, `.btn-secondary`
  for neutral actions, `.btn-success` / `.btn-warning` for explicit state
  actions, `.btn-danger` for destructive actions, and `.btn-ghost` for quiet
  toolbar actions.
- Sizes: default, `.btn-sm` (compact), `.btn-lg` (touch-friendly primary
  actions), `.btn-block` for full-width mobile/form actions. `.icon-btn` is for
  icon-only toolbar buttons with an accessible label; `.link-btn` is for inline
  text actions; `.btn-mini` is for dense card controls.
- Labels should be verbs and explain the result. Destructive actions must
  confirm before changing state.
- A button must not look enabled while a request is pending. Use
  `.is-pending`, which hides the label and shows a spinner, and keep the
  authoritative state in the synced UI.

### Badges and status indicators

- `.badge` is a compact pill for state or counts, with `.badge-success`,
  `.badge-warning`, `.badge-danger`, `.badge-accent` or `.badge-neutral`.
- `.status-dot` is a 6–10 px indicator that must sit next to a readable label,
  never stand alone for a required meaning. Sync pills (`.sync-pill`) use the
  same rule: color is reinforced by text and a dot.
- `.meta-chip` and `.scene-chip` are compact chips for scene names and
  metadata. `.scene-chip.is-current` marks the active item; disabled chips get
  `.is-disabled`.

### Cards and panels

- `.card` with `.card-head`, `.card-title`, `.card-sub`, `.card-body` and
  `.card-foot` is the standard container. Keep one clear card title and put the
  primary action in the header or footer, not floating in the body.
- `.card-icon` is a 26 px icon tile; `.metric-card` is for measured values.
- Avoid nested cards more than one level deep. Use `.endpoint-card` or
  `.node-card` for smaller repeated items inside a card.
- Tables live in `.table-wrap` so narrow screens scroll horizontally inside
  the wrapper instead of breaking the page.

### Inputs and forms

- Wrap each control in `.field` with `.field-label` and an optional
  `.field-hint`. Use `.form-grid` (two columns) or `.form-row` for compact
  rows; collapse to one column on narrow screens.
- Text inputs, selects and textareas use the shared 36 px minimum height,
  `--bg` well, `--border` and `--radius-md`. Checkboxes and radios use
  `accent-color: var(--accent)`. Toggles use `.switch`.
- Secrets stay masked in the UI and in responses; provide an explicit reveal or
  copy action instead of showing secrets by default.
- Show validation errors next to the field or in a visible `.setup-error` /
  alert region, describe how to fix the problem, and keep the label associated
  with the control.

### Dialogs and toasts

- Modal dialogs use `.dialog-backdrop` + `.dialog-card`, with `.dialog-head`,
  `.dialog-close` and `.dialog-body`. The shortcuts dialog and other
  dashboard dialogs follow this pattern; native `<dialog>` elements use the
  same visual tokens and backdrop.
- Dialogs must be keyboard operable: focus moves into the dialog, Escape
  closes it, focus returns to the trigger, and the close control has an
  accessible name.
- `.toast` messages appear in `.toasts` and use `.is-success`, `.is-warning`
  or `.is-danger` variants. Toasts supplement persistent state; they do not
  replace it. Auto-dismiss non-critical toasts, but keep errors readable.

### Empty, loading and error states

- `.empty-state` (with a 22 px stroke icon, a short heading and one sentence of
  explanation) is the default for empty lists and unavailable features. Offer
  at most one primary action, and keep secondary actions only when they serve
  a different useful path.
- Be honest about unavailable data: show "unavailable" or "not connected" with
  a reason instead of zeros or invented values.
- Loading placeholders use `.loading-line`; do not show a spinner forever
  without a timeout or error state. See the
  [empty-states reference](design/empty-states.md) for example copy and
  accessibility notes; its light preview is a design reference, not a
  dashboard theme.

## Interaction states

| State | Expected treatment |
| --- | --- |
| Focus | `:focus-visible` uses a 2 px `--accent` outline with 2 px offset and small radius. Text fields add `--focus-ring` (`0 0 0 3px var(--accent-soft)`). Never remove focus outlines without a visible replacement |
| Hover | Change background/border/text with `--transition`; keep contrast readable and do not rely on hover for functionality |
| Active | Subtle 1 px press transform on buttons; selected controls use `.is-selected` or chip/current styles |
| Disabled | `opacity: 0.48` and `cursor: not-allowed`; disabled controls still need enough contrast to read why they are unavailable, with nearby explanatory text when needed |
| Loading / pending | `.is-pending` on buttons and `.loading-line` skeletons; disable duplicate submissions and announce results with an existing live region or status text |
| Error / success / warning | Pair `.badge-*`, `.banner-*`, `.state-box` and `.toast` variants with explicit text and an icon; validation messages explain the cause and fix |

## Icon rules

- Icons come from the inline SVG sprite at the top of
  [`streamkit/web/index.html`](../streamkit/web/index.html) (`<symbol id="i-...">`
  using 24×24 viewBoxes, `fill="none"`, `stroke="currentColor"`). Do not link an
  icon CDN or add a build pipeline.
- Use `<svg class="icon" aria-hidden="true"><use href="#i-name"></use></svg>`.
  The default `.icon` size is 16 px. Buttons use 15 px, card titles 14 px,
  link buttons and chips 12–13 px, and empty/error states 20–22 px. Keep
  controls in the 16–20 px range unless a compact chip needs 12–13 px.
- No emoji icons. If a new glyph is needed, add a simple stroke symbol to the
  sprite with consistent 1.8–2 px stroke width and round caps/joins.
- Decorative icons get `aria-hidden="true"`; icon-only controls need an
  `aria-label` or visible label. Do not rely on an icon alone to explain a
  status or error.

## Responsive and accessibility checks

The shell adapts at the existing breakpoints in `styles.css` (1400, 1120, 860,
420 px plus page-specific 800/760/600/520 px rules). Sidebar navigation becomes
a drawer below 1120 px; the mobile control dock and compact forms are tuned for
390 px. Keep primary touch targets at least 44 px high where practical.

Before opening a UI pull request:

1. Use tokens; no new hardcoded palette values unless the token layer is
   extended with a documented token.
2. Tab through the changed controls and confirm visible focus and sensible
   order; test Escape/close behavior for dialogs.
3. Check the layout at 1280 px desktop and 390 px mobile, including long
   names, empty states and unavailable states.
4. Check contrast for any new color pair and verify statuses still read without
   color or animation (including `prefers-reduced-motion` and forced colors).
5. Run `node --check streamkit/web/app.js` and
   `python -m unittest discover -s tests -v`.

This guide covers patterns, not a full visual audit of every page. If a change
needs a new component or token, document it here and in `styles.css` in the
same change.
