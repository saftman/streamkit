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

Logo designed for StreamKit by [@umarcodes](https://github.com/umarcodes), under the repository's MIT licence.

The wordmark is outlined from [Sora](https://github.com/sora-xor/sora-font) Bold, copyright 2019 The Sora Project Authors, licensed under the [SIL Open Font License 1.1](https://openfontlicense.org). The font itself is not included. There is no other third-party artwork.
