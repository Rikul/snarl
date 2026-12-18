# Review artefacts

Working notes and checks from the UI/UX pass. Nothing here is part of the package.

## `audit.py`

Opens a generated report in headless Chromium and asserts the things that are easy to break
and hard to see:

- no horizontal overflow on the Files, Functions, Classes and Hotspots tabs at 390 px
- every text colour (A–F grades, secondary text, links) reaches WCAG AA (4.5:1) against both
  surfaces (`--bg` and `--panel`), in light and dark mode
- every interactive tree row and sort header is focusable, and Enter on a header sorts
- tabs carry `role="tab"`/`aria-selected`, every `th` has `scope="col"`, every table has a
  caption, the filter input has a label and the row count is an `aria-live` region
- the page has a `<noscript>` fallback and logs no console errors

```bash
snarl . --html -o /tmp/report.html
uv run --with playwright python review/audit.py /tmp/report.html
```

Playwright's own Chromium is used if installed; otherwise a system Chrome is picked up via
`--exe /usr/bin/google-chrome` or `CHROMIUM_PATH`. It exits 1 on any failure, so it can be
wired into CI unchanged.

## `shots/`

Screenshots from this pass, taken on the snarl repository itself (38 files):

| File | What it shows |
|---|---|
| `10-before-files-light.png` | `main`: C grade at 2.93:1, B at 4.22:1 |
| `10-after-files-light.png` | C at 4.73:1, B at 4.69:1 |
| `11-before-mobile.png` | `main` at 390 px: the page is 736 px wide and scrolls sideways |
| `11-after-mobile.png` | 390 px: the tables scroll inside their own box, the page does not |
| `12-after-files-dark.png` | dark mode, unchanged palette |
| `13-after-hotspot-tooltip.png` | the chart tooltip, now positioned in viewport space |
| `14-after-hotspot-mobile.png` | the chart keeps a 720 px minimum width instead of shrinking to ~4 px labels |
| `15-after-no-javascript.png` | the `<noscript>` fallback: worst files and the grade distribution |
