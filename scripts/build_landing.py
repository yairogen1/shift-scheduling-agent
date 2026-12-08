"""Build the GitHub Pages landing page (docs/index.html) from the eval results.

Every number on the page comes from this script: c/R and Wilson intervals from
eval/results/*.jsonl, the weighted model score from scripts/model_selection.py, and the
dataset sizes from tools/data.py. Re-run it after every eval run so the page stays in sync.

Usage:  .venv/bin/python -m scripts.build_landing
Writes: docs/index.html, docs/assets/model_comparison.svg, docs/assets/accuracy_by_type.svg
Template: scripts/landing_template.html (Nerfies layout, CC BY-SA 4.0, credited in the footer).
"""

from __future__ import annotations

import html
import shutil
from pathlib import Path
from string import Template

from eval.grading import load_questions
from eval.report import QUESTION_TYPES, RESULTS_DIR, SERIES, load_results, summarize
from scripts.model_selection import hebrew_question_ids, score_model
from tools.data import load_dataset

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
ASSETS = DOCS / "assets"
TEMPLATE = Path(__file__).resolve().parent / "landing_template.html"

# Links. Empty VIDEO_ID / REPORT_URL render a "coming soon" placeholder instead of a dead link.
REPO_URL = "https://github.com/yairogen1/shift-scheduling-agent"
DEMO_URL = "https://shift-scheduling-agent.streamlit.app"
VIDEO_ID = "tmJHUp013ew"  # unlisted demo video, https://youtu.be/tmJHUp013ew
REPORT_URL = "report.pdf"  # docs/report.pdf, exported from docs/report.md

TYPE_NAMES = {"regular": "רגילות", "edge": "מקרי קצה", "no_answer": "בלי תשובה"}


def overlap(a: tuple[float, float], b: tuple[float, float]) -> bool:
    return a[0] <= b[1] and b[0] <= a[1]


def comparison_svg(models: list[dict], chosen: str) -> str:
    """One row per model: dot = c/R, line = Wilson 95%. The chosen model is labelled."""
    left, right, top, row_h, plot_w = 250, 40, 52, 46, 400
    width, height = left + plot_w + right, top + row_h * len(models) + 44
    x = lambda p: left + p * plot_w  # noqa: E731
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
         f'viewBox="0 0 {width} {height}" font-family="Helvetica, Arial, sans-serif" '
         'font-size="13" role="img" aria-label="Success rate per model with Wilson 95% '
         'interval">',
         f'<rect width="{width}" height="{height}" fill="#fcfcfb"/>',
         f'<text x="{left}" y="24" font-size="14" font-weight="600" fill="#0b0b0b">'
         'Success rate per model (dot = c/R, line = Wilson 95%)</text>']
    lo_axis = 0.5  # every interval so far is above 50%; zooming makes the overlap visible
    xs = lambda p: x((p - lo_axis) / (1 - lo_axis))  # noqa: E731
    bottom = top + row_h * len(models)
    for t in (0.5, 0.6, 0.7, 0.8, 0.9, 1.0):
        o.append(f'<line x1="{xs(t):.1f}" x2="{xs(t):.1f}" y1="{top - 8}" y2="{bottom}" '
                 'stroke="#e4e3df"/>'
                 f'<text x="{xs(t):.1f}" y="{bottom + 18}" text-anchor="middle" '
                 f'fill="#52514e">{t:.0%}</text>')
    for i, m in enumerate(models):
        cy = top + row_h * i + row_h / 2
        color = SERIES[i % len(SERIES)]
        mark = " (chosen)" if m["label"] == chosen else ""
        bold = ' font-weight="600"' if mark else ""
        o.append(f'<text x="{left - 14}" y="{cy + 5}" text-anchor="end" fill="#0b0b0b"{bold}>'
                 f'{html.escape(m["short"])}{mark}</text>')
        o.append(f'<line x1="{xs(m["lo"]):.1f}" x2="{xs(m["hi"]):.1f}" y1="{cy}" y2="{cy}" '
                 f'stroke="{color}" stroke-width="3" stroke-linecap="round"/>')
        for end in (m["lo"], m["hi"]):
            o.append(f'<line x1="{xs(end):.1f}" x2="{xs(end):.1f}" y1="{cy - 7}" '
                     f'y2="{cy + 7}" stroke="{color}" stroke-width="2"/>')
        p = m["c"] / m["n"]
        o.append(f'<circle cx="{xs(p):.1f}" cy="{cy}" r="6" fill="{color}" stroke="#fcfcfb" '
                 f'stroke-width="2"><title>{html.escape(m["label"])}: {m["c"]}/{m["n"]} = '
                 f'{p:.0%} (95% CI {m["lo"]:.0%}–{m["hi"]:.0%})</title></circle>'
                 f'<text x="{xs(p):.1f}" y="{cy - 12}" text-anchor="middle" fill="#52514e" '
                 f'font-size="12">{m["c"]}/{m["n"]}</text>')
    o.append(f'<text x="{left}" y="{height - 6}" fill="#8a8984" font-size="11">'
             'x axis starts at 50%</text>')
    o.append("</svg>")
    return "\n".join(o)


def short_name(label: str) -> str:
    return label.split(" (")[0]


def build() -> dict[str, str]:
    """Return the template fields; also writes the two SVG charts into docs/assets."""
    results = load_results()
    if len(results) < 2:
        raise SystemExit(f"need results for 2+ models in {RESULTS_DIR}")
    hebrew_ids = hebrew_question_ids()
    models = []
    for label, recs in results.items():
        s = score_model(recs, hebrew_ids)
        rows = summarize(recs)["rows"]
        models.append({"label": label, "short": short_name(label), "rows": rows, **s})
    chosen = max(models, key=lambda m: m["S"])
    others = [m for m in models if m is not chosen]

    ASSETS.mkdir(parents=True, exist_ok=True)
    (ASSETS / "model_comparison.svg").write_text(
        comparison_svg(models, chosen["label"]), encoding="utf-8")
    shutil.copyfile(RESULTS_DIR / "accuracy.svg", ASSETS / "accuracy_by_type.svg")

    table = []
    for m in models:
        cells = "".join(
            f'<td>{m["rows"][t]["c"]}/{m["rows"][t]["R"]}</td>' for t in QUESTION_TYPES)
        cls = ' class="is-selected-model"' if m is chosen else ""
        table.append(
            f'<tr{cls}><th dir="ltr">{html.escape(m["short"])}</th>'
            f'<td>{m["c"]}/{m["n"]}</td>'
            f'<td dir="ltr">[{m["lo"]:.2f}, {m["hi"]:.2f}]</td>{cells}'
            f'<td>{m["median_s"]:.1f}</td><td>{m["S"]:.2f}</td></tr>')
    any_overlap = any(overlap((chosen["lo"], chosen["hi"]), (o["lo"], o["hi"])) for o in others)
    if any_overlap:
        verdict = ("רווחי וילסון של המודלים חופפים, ולכן בסט בגודל הזה אי אפשר לקבוע שמודל "
                   "אחד מדויק יותר. הבחירה נעשתה לפי שאר הקריטריונים בטבלת הבחירה.")
    else:
        verdict = "רווחי וילסון לא חופפים, ולכן ההבדל בדיוק בין המודלים ברור."
    data = load_dataset()
    return {
        "repo_url": REPO_URL,
        "demo_url": DEMO_URL,
        "n_questions": str(len(load_questions())),
        "n_employees": str(len(data.employees)),
        "n_requirements": str(len(data.requirements)),
        "results_rows": "\n".join(table),
        "type_headers": "".join(f"<th>{TYPE_NAMES[t]}</th>" for t in QUESTION_TYPES),
        "chosen_model": html.escape(chosen["short"]),
        "chosen_cr": f'{chosen["c"]}/{chosen["n"]}',
        "chosen_ci": f'[{chosen["lo"]:.2f}, {chosen["hi"]:.2f}]',
        "chosen_score": f'{chosen["S"]:.2f}',
        "chosen_median": f'{chosen["median_s"]:.1f}',
        "others_summary": "; ".join(
            f'{html.escape(o["short"])}: ציון {o["S"]:.2f}, חציון {o["median_s"]:.1f} שניות'
            for o in others),
        "verdict": verdict,
        "video_block": video_block(),
        "report_button": report_button(),
    }


def video_block() -> str:
    if VIDEO_ID:
        return ('<div class="publication-video"><iframe '
                f'src="https://www.youtube-nocookie.com/embed/{VIDEO_ID}?rel=0" '
                'title="סרטון דמו" frameborder="0" allow="encrypted-media; picture-in-picture" '
                'allowfullscreen></iframe></div>')
    return ('<div class="video-placeholder"><span class="icon is-large">'
            '<i class="fas fa-video fa-2x"></i></span>'
            '<p>סרטון הדמו (3–5 דקות) יתווסף כאן בקרוב.</p></div>')


def report_button() -> str:
    if REPORT_URL:
        return (f'<a href="{REPORT_URL}" class="button is-rounded is-dark">'
                '<span class="icon"><i class="fas fa-file-pdf"></i></span>'
                '<span>דוח (PDF)</span></a>')
    return ('<span class="button is-rounded is-dark" disabled title="הדוח יתווסף לפני ההגשה">'
            '<span class="icon"><i class="fas fa-file-pdf"></i></span>'
            '<span>דוח PDF בקרוב</span></span>')


def main() -> None:
    fields = build()
    page = Template(TEMPLATE.read_text(encoding="utf-8")).substitute(fields)
    (DOCS / "index.html").write_text(page, encoding="utf-8")
    # GitHub Pages: serve files as they are (no Jekyll, so report.md is not rendered).
    (DOCS / ".nojekyll").write_text("", encoding="utf-8")
    print(f"wrote {DOCS / 'index.html'} (chosen: {fields['chosen_model']}, "
          f"{fields['chosen_cr']} {fields['chosen_ci']})")


if __name__ == "__main__":
    main()
