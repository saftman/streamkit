# StreamKit logo

**Handoff**: two streams meet at a relay and form an S. Blue is the incoming stream, green is the outgoing one.

## Files

| File | Use it for |
| --- | --- |
| `streamkit-icon-*.svg` | The icon on its own, from 32 px up |
| `streamkit-lockup-*.svg` | The icon beside the StreamKit wordmark |
| `streamkit-favicon.svg` | Browser tabs at 16 px only. It has a wider gap, and switches to the light colours when the browser uses a light theme |
| `png/` | Transparent PNGs: icon at 256 and 512 px, lockup at 512 px wide |

The end of each name says which background it is for. `on-dark` and `on-light` are the blue and green versions. `mono-white` goes on dark backgrounds and `mono-black` on light ones.

The SVGs are the editable source. Shapes are named `incoming`, `outgoing` and `wordmark`. The lettering is outlined, so no font is needed, and nothing loads from another file or website.

The dashboard, project site and Linux desktop archive ship the `on-dark` icon as `streamkit-logo.svg`. The dashboard favicon uses the adaptive SVG with an ICO fallback, and the Windows desktop launcher embeds the same ICO. The 16 px ICO entry uses the wider-gap favicon; larger sizes use the full-size mark. The macOS build uses the 512 px `on-dark` PNG. The Pages social preview and release banner use the approved `on-dark` lockup.

## Downloads by background

| Variant | Standalone icon | Horizontal lockup |
| --- | --- | --- |
| Dark background | [SVG](streamkit-icon-on-dark.svg) · [256 px PNG](png/streamkit-icon-on-dark-256.png) · [512 px PNG](png/streamkit-icon-on-dark-512.png) | [SVG](streamkit-lockup-on-dark.svg) · [512 px PNG](png/streamkit-lockup-on-dark-512.png) |
| Light background | [SVG](streamkit-icon-on-light.svg) · [256 px PNG](png/streamkit-icon-on-light-256.png) · [512 px PNG](png/streamkit-icon-on-light-512.png) | [SVG](streamkit-lockup-on-light.svg) · [512 px PNG](png/streamkit-lockup-on-light-512.png) |
| Single color on dark | [SVG](streamkit-icon-mono-white.svg) · [256 px PNG](png/streamkit-icon-mono-white-256.png) · [512 px PNG](png/streamkit-icon-mono-white-512.png) | [SVG](streamkit-lockup-mono-white.svg) · [512 px PNG](png/streamkit-lockup-mono-white-512.png) |
| Single color on light | [SVG](streamkit-icon-mono-black.svg) · [256 px PNG](png/streamkit-icon-mono-black-256.png) · [512 px PNG](png/streamkit-icon-mono-black-512.png) | [SVG](streamkit-lockup-mono-black.svg) · [512 px PNG](png/streamkit-lockup-mono-black-512.png) |

[Adaptive 16 px favicon SVG](streamkit-favicon.svg) · [Current social card PNG](../social-preview.png) · [Current release banner PNG](../streamkit-banner.png)

## Design previews by Umar

![Final Handoff design sheet with dark, light and single-color variants](handoff-final.png)

![Handoff dashboard mockup with sample data and both browser themes](handoff-dashboard-mockup.png)

![Handoff GitHub mockup showing the shared link and README in both themes](handoff-github-preview.png)

[Initial concepts](handoff-concepts.png) · [Favicon refinement and size comparison](handoff-refinement.png) · [Original social preview PNG](original-social-preview.png) · [Original social preview SVG](original-social-preview.svg)

The design thread records the choice of Handoff, the wider gap reserved for 16 px and the approved exports. The dashboard and GitHub images above are design mockups. [Final design handoff](https://github.com/saftman/streamkit/issues/145#issuecomment-8128949700) · [Original social preview contribution](https://github.com/saftman/streamkit/pull/117)

## Colours

| Part | On dark | On light |
| --- | --- | --- |
| Incoming | `#5b9dff` | `#2566d8` |
| Outgoing | `#35d07f` | `#12915a` |
| Wordmark | `#e8eef5` | `#10151c` |

One-colour versions use `#e8eef5` or `#10151c` for everything.

## Spacing and size

- Keep clear space of at least a quarter of the icon's height on every side.
- Use the icon at 32 px or larger, and the favicon file at 16 px.
- Use the lockup at 120 px wide or larger. Below that, use the icon.
- Don't stretch, rotate or recolour the logo, or close the gap between the two shapes.

## Attribution

Logo and design previews by [@umarcodes](https://github.com/umarcodes), StreamKit's volunteer Lead Designer, under the repository's MIT licence.

The wordmark is outlined from [Sora](https://github.com/sora-xor/sora-font) Bold, copyright 2019 The Sora Project Authors, licensed under the [SIL Open Font License 1.1](https://openfontlicense.org). The font itself is not included. There is no other third-party artwork.
