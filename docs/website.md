# StreamKit project website

The public site is served from GitHub Pages at <https://saftman.github.io/streamkit/>.
It is a dependency-free static multi-page site built by `scripts/build_demo_site.py`.

## Structure

- `site/template.html` — shared document shell, navigation, footer and metadata.
- `site/pages/` — page fragments: home, features, downloads, getting started, docs,
  contributors, changelog, roadmap, FAQ and 404.
- `site/assets/css/site.css` — shared dark design system and responsive layout.
- `site/assets/js/site.js` — navigation, reveal animations, hero 3D camera and ambient
  canvas, sticky story, lazy demo iframe, docs filter.
- `site/assets/js/contributors.js` — real-data community constellation canvas.
- `site/assets/js/verify.js` — browser-local SHA-256 checker for release downloads on the
  downloads page; the file never leaves the device and no network request is made.
- `site/assets/icons.svg` — local icon sprite; no external fonts, scripts or CSS.
- `site/data/contributors.json` — generated public contributor and repository data.
- `site/data/checksums.json` — published checksums from the v1.0.0 `SHA256SUMS.txt`,
  embedded into the downloads page at build time.
- `site/demo/` and `streamkit/web/` — the real dashboard interface used by `/demo/`.
- `docs/site-preview/` — small website review screenshots linked from the PR.

Images and logos are copied from `docs/` and `streamkit/web/` at build time. No duplicate
binary assets are stored under `site/`.

## Build locally

```bash
python3 scripts/build_demo_site.py _site
python3 -m http.server 8791 --bind 127.0.0.1 --directory _site
```

Open `http://127.0.0.1:8791/`.

## Contributor data

`scripts/update_site_data.py` uses the standard library and the GitHub API. It collects
the repository description, stars, forks, latest release, human contributors and merged
pull requests with linked closing issues. Bot and automation accounts are excluded from
the public people list. If an API request fails, the existing JSON file is preserved, so
the site keeps its last verified data. In CI the workflow passes `GITHUB_TOKEN`; locally
`--transport gh` uses the authenticated GitHub CLI.

`.github/workflows/contributors.yml` runs the data script together with
`scripts/update_contributors.py` and commits `README.md`, `CONTRIBUTORS.md` and
`site/data/contributors.json` through the existing auto-merged contributor update PR.
A push under `site/**` triggers `.github/workflows/pages.yml` to rebuild and deploy.

## Verified checks

- `python3 -m unittest discover -s tests -q` — 505 tests OK, 2 skipped (Windows, Python 3.11).
- `node --check site/assets/js/site.js` and `contributors.js` — OK.
- Headless Chrome viewport checks at 360×800, 390×844, 768×1024, 1280×720, 1920×1080,
  2560×1440 and 3440×1440: no horizontal overflow and no console errors.
- Browser interactions checked: mobile navigation open/Escape, lazy demo iframe load,
  docs search/category/empty state, sticky story step/panel sync, contributors cards and
  canvas from real data, and the download checksum verifier against the real v1.0.0 wheel
  (matched) and a modified copy (rejected).
- Lighthouse against the built site:
  - Home mobile: Performance 99, Accessibility 100, Best Practices 100, SEO 100.
  - Home desktop: Performance 100, Accessibility 100, Best Practices 100, SEO 100.
  - Contributors mobile: Performance 98, Accessibility 95, Best Practices 100, SEO 100.

Not verified in this environment: real GitHub Pages deployment (requires merge to main),
Linux/macOS browsers and screen-reader testing. Screenshots use synthetic dashboard data.
