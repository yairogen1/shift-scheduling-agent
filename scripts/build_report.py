"""Export docs/report.md to docs/report.pdf (A4, right to left) with headless Chrome.

    python3 scripts/build_report.py

Needs the `markdown` package and Google Chrome; neither is used by the app. The report must stay
within 3 pages (guidelines, section 8), so look at the result after every change of the text.
"""

import re
import subprocess
import tempfile
from pathlib import Path

import markdown

DOCS = Path(__file__).resolve().parent.parent / "docs"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
CSS = """
@page { size: A4; margin: 12mm 13mm; }
body { font-family: 'Arial Hebrew', Arial, sans-serif; font-size: 9.9pt; line-height: 1.4;
       color: #16181b; margin: 0; }
h1 { font-size: 17pt; margin: 0 0 3pt; }
h2 { font-size: 12.5pt; margin: 9pt 0 3pt; border-bottom: 1px solid #b45309; break-after: avoid; }
p { margin: 3pt 0; } ul { margin: 2pt 0; padding-inline-start: 14pt; } li { margin: 2pt 0; }
table { border-collapse: collapse; width: 100%; margin: 4pt 0; font-size: 9pt;
        break-inside: avoid; }
th, td { border: 1px solid #bbb; padding: 2pt 4pt; text-align: right; }
th { background: #eee9df; }
code { font-family: Menlo, monospace; font-size: 8pt; direction: ltr; unicode-bidi: isolate; }
img { display: block; margin: 4pt auto; width: 118mm; }
a { color: #9a4508; }
"""
# Intervals and numeric ranges read left to right: without isolation the right-to-left page
# shows [0.85, 0.98] as [0.98, 0.85].
LTR = re.compile(r"\[[\u200e\u2212+\d.]+, [\u2212+\d.]+\]|(?<![\w.-])\d+\u2013\d+(?![\w.-])")
DATE = re.compile(r"\b20\d\d-\d\d-\d\d\b(?![^<]*>)")  # a date stays on one line; not inside a tag


def main() -> None:
    text = (DOCS / "report.md").read_text(encoding="utf-8")
    body = markdown.markdown(text, extensions=["tables", "sane_lists", "nl2br"])
    body = LTR.sub(lambda m: f'<bdi dir="ltr">{m.group()}</bdi>', body)
    body = DATE.sub(r'<span style="white-space:nowrap">\g<0></span>', body)
    page = (f'<!DOCTYPE html><html lang="he" dir="rtl"><head><meta charset="utf-8">'
            f'<title>סוכן לשיבוץ משמרות במחסן</title><base href="{DOCS.as_uri()}/">'
            f"<style>{CSS}</style></head><body>{body}</body></html>")
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "report.html"
        source.write_text(page, encoding="utf-8")
        subprocess.run([CHROME, "--headless", "--disable-gpu", "--no-pdf-header-footer",
                        f"--user-data-dir={tmp}/profile", "--allow-file-access-from-files",
                        f"--print-to-pdf={DOCS / 'report.pdf'}", source.as_uri()],
                       check=True, capture_output=True, timeout=90)
    print("wrote", DOCS / "report.pdf")


if __name__ == "__main__":
    main()
