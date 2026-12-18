"""Audit a snarl HTML report in a real browser.

Checks the things that are easy to break and hard to see: horizontal overflow on a phone,
WCAG AA contrast for the grade colours in both colour schemes, keyboard access to the
sortable headers and the tree rows, tab ARIA, the <noscript> fallback and console errors.

    uv run --with playwright python review/audit.py snarl-report.html

Uses Playwright's Chromium; set CHROMIUM_PATH (or --exe) to use an installed Chrome.
Exits 1 if anything fails, so it can be wired into CI as-is.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

PHONE = {"width": 390, "height": 844}
DESKTOP = {"width": 1400, "height": 1000}
CONTRAST_MIN = 4.5

# Grade colours are read from the live page, so this measures what a reader sees rather
# than what the stylesheet says. The ratio is taken against the darker of the two surfaces
# a grade can sit on (--bg for the cards, --panel for the tables).
CONTRAST_JS = """() => {
  // Accepts both "#rrggbb" (the CSS variables) and "rgb(r, g, b)" (computed colours).
  const rgb = css => {
    const hex = css.match(/^#([0-9a-fA-F]{6})$/);
    if (hex) return [0, 2, 4].map(i => parseInt(hex[1].slice(i, i + 2), 16));
    return (css.match(/[0-9.]+/g) || []).map(Number).slice(0, 3);
  };
  const lum = css => {
    const v = rgb(css).map(c => {
      c /= 255;
      return c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
    });
    return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2];
  };
  const ratio = (fg, bg) => {
    const [hi, lo] = [lum(fg), lum(bg)].sort((a, b) => b - a);
    return Math.round(((hi + 0.05) / (lo + 0.05)) * 100) / 100;
  };
  const root = getComputedStyle(document.documentElement);
  const surfaces = ["--bg", "--panel"].map(n => root.getPropertyValue(n).trim());
  const out = {};
  // Grades, plus the two other colours that are text: secondary text and links.
  const probes = ["A", "B", "C", "D", "F"].map(g => [g, `.g-${g}`])
    .concat([["muted", ".muted"]]);
  for (const [name, selector] of probes) {
    const el = document.querySelector(selector);
    if (!el) { out[name] = null; continue; }
    const fg = getComputedStyle(el).color;
    out[name] = Math.min(...surfaces.map(bg => ratio(fg, bg)));
  }
  // Links use --accent, which is not on a grade element: check the variable itself.
  out.link = Math.min(...surfaces.map(bg => ratio(root.getPropertyValue("--accent").trim(), bg)));
  return out;
}"""

OVERFLOW_JS = """() => ({
  scrollWidth: document.documentElement.scrollWidth,
  clientWidth: document.documentElement.clientWidth,
})"""

KEYBOARD_JS = """() => {
  // Only rows that do something when clicked: a file with no functions is not a control.
  const rows = [...document.querySelectorAll("tr.dir-row, tr.file-row.has-fns")];
  const heads = [...document.querySelectorAll("th[data-sort]")];
  return {
    rows: rows.length,
    unfocusableRows: rows.filter(r => r.tabIndex < 0).length,
    heads: heads.length,
    unfocusableHeads: heads.filter(h => h.tabIndex < 0).length,
    headsWithoutAriaSort: heads.filter(h => !h.hasAttribute("aria-sort")).length,
    tabs: [...document.querySelectorAll('[role="tablist"] [role="tab"]')].length,
    selectedTabs: [...document.querySelectorAll('[role="tab"]')]
      .filter(t => t.getAttribute("aria-selected") === "true").length,
    tabsWithoutAriaSelected: [...document.querySelectorAll('[role="tab"]')]
      .filter(t => !t.hasAttribute("aria-selected")).length,
    label: document.querySelector("label[for=filter]")?.textContent?.trim() || "",
    countIsLive: document.getElementById("count")?.getAttribute("aria-live") === "polite",
    captions: document.querySelectorAll("table caption").length,
    tables: document.querySelectorAll("table").length,
    scopedHeads: [...document.querySelectorAll("th")].filter(t => t.scope === "col").length,
    unscopedHeads: [...document.querySelectorAll("th")].filter(t => t.scope !== "col").length,
    noscript: !!document.querySelector("noscript"),
    skippedPanel: !!document.querySelector("details.skipped"),
    importColumn: !!document.querySelector("th.col-import_count"),
    commentColumn: !!document.querySelector("th.col-comment_lines"),
  };
}"""

# The payload holds every function; the first one by score is a name we know is there.
FIRST_FUNCTION_JS = """() => {
  const data = JSON.parse(document.getElementById("data").textContent);
  const fns = data.files.flatMap(f => f.functions);
  return fns.sort((a, b) => a.score - b.score)[0]?.name || "";
}"""


class Audit:
    def __init__(self) -> None:
        self.failures: list[str] = []
        self.notes: list[str] = []

    def check(self, ok: bool, label: str, detail: str = "") -> None:
        print(f"  {'PASS' if ok else 'FAIL'}  {label}{f' — {detail}' if detail else ''}")
        if not ok:
            self.failures.append(f"{label}{f' — {detail}' if detail else ''}")

    def note(self, text: str) -> None:
        print(f"  ..    {text}")
        self.notes.append(text)


def launch(pw, exe: str | None):
    if exe:
        return pw.chromium.launch(executable_path=exe)
    try:
        return pw.chromium.launch()
    except Exception as e:  # no bundled Chromium: fall back to a system Chrome
        fallback = os.environ.get("CHROMIUM_PATH") or "/usr/bin/google-chrome"
        if Path(fallback).exists():
            print(f"note: bundled Chromium unavailable ({e}); using {fallback}")
            return pw.chromium.launch(executable_path=fallback)
        raise


def audit(url: str, exe: str | None) -> Audit:
    a = Audit()
    with sync_playwright() as pw:
        browser = launch(pw, exe)
        try:
            for scheme in ("light", "dark"):
                print(f"\n[{scheme}]")
                page = browser.new_page(viewport=DESKTOP, color_scheme=scheme)
                errors: list[str] = []
                page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(url, wait_until="load")
                page.wait_for_selector("#view table")

                contrast = page.evaluate(CONTRAST_JS)
                measured = {k: r for k, r in contrast.items() if r is not None}
                low = {k: r for k, r in measured.items() if r < CONTRAST_MIN}
                a.check(not low, f"all text colours >= {CONTRAST_MIN}:1",
                        f"{low}" if low else
                        f"lowest {min(measured.values())}:1 ({len(measured)} colours)")

                a.check(not errors, "no console errors", "; ".join(errors[:3]))

                # Every row and header is reachable and announces itself.
                page.click("#expand-all")
                page.wait_for_selector("tr.file-row")
                kb = page.evaluate(KEYBOARD_JS)
                a.check(kb["unfocusableRows"] == 0, "interactive tree rows are focusable",
                        f"{kb['unfocusableRows']} of {kb['rows']} are not")
                a.check(kb["unfocusableHeads"] == 0, "sort headers are focusable",
                        f"{kb['unfocusableHeads']} of {kb['heads']} are not")
                a.check(kb["headsWithoutAriaSort"] == 0, "sort headers have aria-sort")
                a.check(kb["tabs"] > 0 and kb["tabsWithoutAriaSelected"] == 0,
                        "tabs have role=tab and aria-selected", f"{kb['tabs']} tabs")
                a.check(kb["selectedTabs"] == 1, "exactly one tab is selected",
                        f"{kb['selectedTabs']} selected")
                a.check(kb["countIsLive"], "the row count is an aria-live region")
                a.check(kb["unscopedHeads"] == 0, "every table header has scope=col",
                        f"{kb['unscopedHeads']} without")
                a.check(kb["captions"] >= kb["tables"], "every table has a caption",
                        f"{kb['captions']} captions, {kb['tables']} tables")
                a.check(kb["label"] != "", "the filter input has a label", kb["label"])
                a.check(kb["noscript"], "the page has a <noscript> fallback")
                a.check(kb["importColumn"] and kb["commentColumn"],
                        "the Files tab shows the import and comment columns")

                try:
                    # Filtering by a function name must lead to the function, not just its
                    # file: it is listed first and highlighted (U7).
                    name = page.evaluate(FIRST_FUNCTION_JS)
                    page.fill("#filter", name)
                    page.click("tr.file-row.has-fns")
                    page.wait_for_selector("tr.detail mark.hit")
                    first = page.eval_on_selector("tr.detail tbody tr:first-child",
                                                  "el => el.textContent")
                    a.check(name in first and page.locator("tr.detail mark.hit").count() > 0,
                            "a function-name filter highlights and ranks the match", name)
                except Exception as e:  # noqa: BLE001 - report it, keep auditing
                    a.check(False, "a function-name filter highlights and ranks the match",
                            f"{type(e).__name__}: {e}")
                page.fill("#filter", "")

                # The placeholder and the label follow the tab (U6).
                page.click('[role="tab"]:has-text("Classes")')
                placeholder = page.get_attribute("#filter", "placeholder") or ""
                a.check("class" in placeholder.lower(),
                        "the filter placeholder matches the tab", placeholder)
                page.click('[role="tab"]:has-text("Files")')

                # Print: the toolbar, the tabs and the widest columns are dropped, but the
                # columns a review needs stay (U11).
                page.emulate_media(media="print")
                printed = page.evaluate("""() => {
                  const hidden = sel => {
                    const el = document.querySelector(sel);
                    return !el || getComputedStyle(el).display === "none";
                  };
                  return {toolbar: hidden(".toolbar"), tabs: hidden(".tabs"),
                          churn: hidden(".col-churn"), sloc: !hidden(".col-sloc"),
                          name: !hidden(".col-name")};
                }""")
                a.check(all(printed.values()),
                        "print drops the toolbar, the tabs and the wide columns",
                        str(printed))
                page.emulate_media(media="screen")

                # Enter on a focused sort header sorts by it.
                before = page.eval_on_selector("th[data-sort]", "el => el.getAttribute('aria-sort')")
                page.focus("th[data-sort]")
                page.keyboard.press("Enter")
                after = page.eval_on_selector("th[data-sort]", "el => el.getAttribute('aria-sort')")
                a.check(before != after, "Enter on a sort header sorts",
                        f"{before} -> {after}")

                page.close()

            print("\n[phone 390px]")
            page = browser.new_page(viewport=PHONE, color_scheme="light")
            page.goto(url, wait_until="load")
            page.wait_for_selector("#view table")
            page.click("#expand-all")
            page.wait_for_selector("tr.file-row")
            for tab in ("Files", "Functions", "Classes", "Hotspots"):
                link = page.query_selector(f'[role="tab"]:has-text("{tab}")')
                if not link:
                    continue
                link.click()
                page.wait_for_selector("#view")
                size = page.evaluate(OVERFLOW_JS)
                over = size["scrollWidth"] - size["clientWidth"]
                a.check(over <= 1, f"no horizontal overflow on {tab} at 390px",
                        f"{over}px wider")
            page.close()
        finally:
            browser.close()
    return a


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="the HTML report to audit")
    parser.add_argument("--exe", help="Chrome/Chromium binary to drive")
    args = parser.parse_args()
    if not args.report.is_file():
        print(f"no such report: {args.report}", file=sys.stderr)
        return 2

    result = audit(args.report.resolve().as_uri(), args.exe)
    print(f"\n{len(result.failures)} failure(s)")
    for failure in result.failures:
        print(f"  - {failure}")
    return 1 if result.failures else 0


if __name__ == "__main__":
    sys.exit(main())
