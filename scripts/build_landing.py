"""Build the GitHub Pages landing page (docs/index.html) from the eval results.

Every number on the page comes from this script: c/R (run 1) and Wilson intervals from the
results folder named on the command line, the weighted model score from
scripts/model_selection.py, and the dataset sizes from tools/data.py. The holdout table comes from
eval/holdout_summary.toml (reported counts; the intervals are computed here). Re-run it after
every eval run so the page stays in sync.

Two different things, never derived from each other: the leader is the model with the highest
weighted score; the chosen model is the team's decision, read from config.toml (shown_models).

Usage:  .venv/bin/python -m scripts.build_landing eval/results/final
Writes: docs/index.html, docs/assets/model_comparison.svg, docs/assets/accuracy_by_type.svg,
        docs/assets/csp_comparison.svg (copied from eval/results; the phase-2 section reads
        its numbers from eval/results/csp_comparison.md and monte_carlo.md)
Template: scripts/landing_template.html (Nerfies layout, CC BY-SA 4.0, credited in the footer).
"""

from __future__ import annotations

import html
import shutil
import statistics
import sys
import tomllib
from pathlib import Path
from string import Template

from eval.failure_reading import COURSE, OUTSIDE, READING_FILE, hebrew_summary
from eval.grading import load_questions
from eval.report import (
    QUESTION_TYPES,
    RESULTS_DIR,
    SERIES,
    load_results,
    summarize,
    wilson,
)
from scripts.model_selection import hebrew_question_ids, score_model
from tools.data import load_dataset
from ui.model_choice import chosen_label

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
ASSETS = DOCS / "assets"
TEMPLATE = Path(__file__).resolve().parent / "landing_template.html"
HOLDOUT = ROOT / "eval" / "holdout_summary.toml"

# Links. Empty VIDEO_ID / REPORT_URL render a "coming soon" placeholder instead of a dead link.
REPO_URL = "https://github.com/yairogen1/shift-scheduling-agent"
DEMO_URL = "https://shift-scheduling-agent.streamlit.app"
VIDEO_ID = "aeGlGLNa5bM"  # unlisted demo video, https://youtu.be/aeGlGLNa5bM
REPORT_URL = "report.pdf"  # docs/report.pdf, exported from docs/report.md

# Phase 2: summary-table method name -> (Hebrew name, key in the per-scenario table)
CSP_METHODS = {
    "Classic CSP (backtracking)": ("CSP קלאסי (backtracking)", "csp"),
    "CP-SAT tool alone": ("CP-SAT לבד", "cpsat"),
    "LLM only (no tools)": ("מודל שפה בלבד, בלי כלים", "llm_only"),
    "Agent (LLM + tools)": ("הסוכן (מודל + כלים)", "agent"),
}
MC_METHODS = {"cpsat": "CP-SAT", "backtracking": "CSP קלאסי (backtracking)", "agent": "הסוכן"}

TYPE_NAMES = {"regular": "רגילות", "edge": "מקרי קצה", "no_answer": "בלי תשובה"}


def overlap(a: tuple[float, float], b: tuple[float, float]) -> bool:
    return a[0] <= b[1] and b[0] <= a[1]


def comparison_svg(models: list[dict], chosen: str, leader: str) -> str:
    """One row per model: dot = c/R, line = Wilson 95%. The chosen model and the model with the
    highest weighted score are labelled; they can be the same one."""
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
        roles = [name for name, label in (("chosen", chosen), ("top score", leader))
                 if m["label"] == label]
        mark = f" ({', '.join(roles)})" if roles else ""
        bold = ' font-weight="600"' if m["label"] == chosen else ""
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


def md_table(path: Path, after: str | None = None) -> list[dict[str, str]]:
    """Rows of the first markdown table in `path` (after the line `after`, if given)."""
    lines = path.read_text(encoding="utf-8").splitlines()
    if after is not None:
        lines = lines[lines.index(after) + 1:]
    start = next(i for i, line in enumerate(lines) if line.startswith("|"))
    block = []
    for line in lines[start:]:
        if not line.startswith("|"):
            break
        block.append([c.strip() for c in line.strip().strip("|").split("|")])
    header, rows = block[0], block[2:]
    return [dict(zip(header, r, strict=True)) for r in rows]


def csp_section() -> dict[str, str]:
    """Template fields of the phase-2 section, copied from the two result files."""
    path = RESULTS_DIR / "csp_comparison.md"
    changes: dict[str, list[int]] = {}
    for r in md_table(path, after="## Per scenario"):
        if r["changes"].isdigit() and r["status"] != "infeasible":
            changes.setdefault(r["method"], []).append(int(r["changes"]))
    rows = []
    for r in md_table(path, after="## Summary"):
        name, key = CSP_METHODS[r["method"]]
        ch = changes.get(key, [])
        span = (f"{min(ch)}–{max(ch)}" if min(ch) != max(ch) else str(ch[0])) if ch else "–"
        cls = ' class="is-selected-model"' if key == "agent" else ""
        rows.append(f'<tr{cls}><th>{html.escape(name)}</th><td>{r["correct"]}</td>'
                    f'<td dir="ltr">{span}</td><td>{r["median s"]}</td>'
                    f'<td>{r["requests"]}</td><td>{r["explains a missing worker"]}</td></tr>')
    mc = []
    for r in md_table(RESULTS_DIR / "monte_carlo.md"):
        cls = ' class="is-selected-model"' if r["method"] == "agent" else ""
        mc.append(f'<tr{cls}><th>{MC_METHODS[r["method"]]}</th>'
                  f'<td>{r["events handled"]}</td><td>{r["all events handled c/R"]}</td>'
                  f'<td dir="ltr">{r["Wilson 95%"]}</td>'
                  f'<td dir="ltr">{r["mean changes per repair (CP-SAT minimum)"]}</td>'
                  f'<td>{r["median s per event"]}</td></tr>')
    shutil.copyfile(RESULTS_DIR / "csp_comparison.svg", ASSETS / "csp_comparison.svg")
    return {"csp_rows": "\n".join(rows), "mc_rows": "\n".join(mc)}


def stable_count(records: list[dict]) -> tuple[int, int]:
    """(questions right in every run, questions): the stability measure."""
    by_id: dict[str, list[bool]] = {}
    for r in records:
        if r["correct"] is not None:
            by_id.setdefault(r["id"], []).append(r["correct"])
    return sum(all(v) for v in by_id.values()), len(by_id)


def holdout_section() -> dict[str, str]:
    """Template fields of the holdout table. Never pooled with the development questions."""
    data = tomllib.loads(HOLDOUT.read_text(encoding="utf-8"))
    n, total = data["questions"], data["questions"] * data["runs"]
    rows = []
    for label, m in data["models"].items():
        cells = ""
        for c in (m["run1"], m["stable"]):
            lo, hi = wilson(c, n)
            cells += f'<td>{c}/{n}</td><td dir="ltr">[{lo:.2f}, {hi:.2f}]</td>'
        rows.append(f'<tr><th dir="ltr">{html.escape(short_name(label))}</th>{cells}'
                    f'<td>{m["all_runs"]}/{total}</td></tr>')
    diff, lo, hi = data["difference"]["run1"]
    review = data["codex_review"]["execution_and_answer"]
    said = [f'<span class="ltr">{html.escape(short_name(label))}</span> עבר {m["run1"]} מתוך {n}'
            for label, m in review.items()]
    return {"holdout_rows": "\n".join(rows), "holdout_n": str(n),
            "holdout_diff": f"{diff} [{lo:+}, {hi:+}]",
            "review_summary": ", ".join(said)}


def short_name(label: str) -> str:
    return label.split(" (")[0]


def same_day_speed(a: list[dict], b: list[dict]) -> tuple[int, float, float]:
    """(n, median a, median b) over the conversations both models ran on the same day.

    Provider speed changes from day to day, so this is the fair speed comparison.
    """
    def by_key(records: list[dict]) -> dict[tuple, float]:
        return {(r["id"], r["run"], r["time"][:10]): r["seconds"]
                for r in records if r["correct"] is not None}
    x, y = by_key(a), by_key(b)
    both = sorted(x.keys() & y.keys())
    if not both:
        return 0, 0.0, 0.0
    return len(both), statistics.median(x[k] for k in both), statistics.median(y[k] for k in both)


def speed_note(results: dict[str, list[dict]], chosen: dict, others: list[dict]) -> str:
    out = []
    for o in others:
        n, mine, theirs = same_day_speed(results[chosen["label"]], results[o["label"]])
        if n:
            out.append(f"מהירות הספק משתנה מיום ליום, ולכן השוונו גם רק את {n} השיחות ששני "
                       f"המודלים הריצו באותו יום: חציון {mine:.1f} שניות במודל שנבחר, מול "
                       f'{theirs:.1f} ב-<span class="ltr">{html.escape(o["short"])}</span>.')
    return " ".join(out)


def ranking_note(leader: dict, chosen: dict) -> str:
    """Say who leads the weighted table, also when it is not the chosen model."""
    if leader is chosen:
        return f'המודל שנבחר קיבל גם את הציון המשוקלל הגבוה ביותר ({chosen["S"]:.2f}).'
    return (f'<strong>הציון המשוקלל הגבוה ביותר הוא של <span class="ltr">'
            f'{html.escape(leader["short"])}</span>:</strong> {leader["S"]:.2f}, לעומת '
            f'{chosen["S"]:.2f} למודל שנבחר. חציון הזמן שלו {leader["median_s"]:.1f} שניות, לעומת '
            f'{chosen["median_s"]:.1f}.')


def failures_note(folder: Path, chosen: dict, records: list[dict]) -> str:
    """The failed runs of the chosen model by class, where a reading of them exists."""
    if not (folder / READING_FILE).exists():
        return ""
    graded = [r for r in records if r["correct"] is not None]
    failed = sum(not r["correct"] for r in graded)
    return (f'<strong>הכשלים של <span class="ltr">{html.escape(chosen["short"])}</span>.</strong> '
            f"הבודק פסל {failed} מ-{len(graded)} הריצות. בקריאה חוזרת של Claude, לפי ארבע "
            f"הקטגוריות של הקורס: {hebrew_summary(folder, COURSE)}. בנפרד: "
            f"{hebrew_summary(folder, OUTSIDE)}. הציון הרשמי לא השתנה.")


def build(folder: Path) -> dict[str, str]:
    """Return the template fields for the results in `folder`.

    Also writes the two SVG charts into docs/assets."""
    results = load_results(folder)
    if len(results) < 2:
        raise SystemExit(f"need results for 2+ models in {folder}")
    hebrew_ids = hebrew_question_ids()
    models = []
    for label, recs in results.items():
        s = score_model(recs, hebrew_ids)
        rows = summarize(recs)["rows"]
        models.append({"label": label, "short": short_name(label), "rows": rows, **s})
    leader = max(models, key=lambda m: m["S"])
    chosen = next((m for m in models if m["label"] == chosen_label()), None)
    if chosen is None:
        raise SystemExit(f"{folder} has no results of the chosen model, {chosen_label()}")
    others = [m for m in models if m is not chosen]

    ASSETS.mkdir(parents=True, exist_ok=True)
    (ASSETS / "model_comparison.svg").write_text(
        comparison_svg(models, chosen["label"], leader["label"]), encoding="utf-8")
    chart = (folder / "accuracy.svg").read_text(encoding="utf-8")
    for m in models:  # the full labels run past the edge of the legend
        full, short = html.escape(m["label"]), html.escape(m["short"])
        chart = chart.replace(f">{full}</text>", f">{short}</text>")
    (ASSETS / "accuracy_by_type.svg").write_text(chart, encoding="utf-8")

    table = []
    for m in models:
        cells = "".join(
            f'<td>{m["rows"][t]["c"]}/{m["rows"][t]["R"]}</td>' for t in QUESTION_TYPES)
        cls = ' class="is-selected-model"' if m is chosen else ""
        stable, asked = stable_count(results[m["label"]])
        table.append(
            f'<tr{cls}><th dir="ltr">{html.escape(m["short"])}</th>'
            f'<td>{m["c"]}/{m["n"]}</td>'
            f'<td dir="ltr">[{m["lo"]:.2f}, {m["hi"]:.2f}]</td>{cells}'
            f'<td>{stable}/{asked}</td>'
            f'<td>{m["median_s"]:.1f}</td><td>{m["S"]:.2f}</td></tr>')
    any_overlap = any(overlap((chosen["lo"], chosen["hi"]), (o["lo"], o["hi"])) for o in others)
    if any_overlap:
        verdict = ("רווחי וילסון של המודלים חופפים, ולכן בסט בגודל הזה אי אפשר לקבוע שמודל "
                   "אחד מדויק יותר.")
    else:
        verdict = "רווחי וילסון לא חופפים, ולכן ההבדל בדיוק בין המודלים ברור."
    data = load_dataset()
    return {
        "repo_url": REPO_URL,
        "demo_url": DEMO_URL,
        "n_questions": str(len(load_questions())),
        "n_employees": str(len(data.employees)),
        "n_week_requirements": str(len(data.requirements) // len(data.weeks)),
        "n_shifts": str(7 * 3),
        "n_assignments": str(len(data.baseline)),
        "results_rows": "\n".join(table),
        "type_headers": "".join(f"<th>{TYPE_NAMES[t]}</th>" for t in QUESTION_TYPES),
        "chosen_model": html.escape(chosen["short"]),
        "chosen_cr": f'{chosen["c"]}/{chosen["n"]}',
        "chosen_ci": f'[{chosen["lo"]:.2f}, {chosen["hi"]:.2f}]',
        "chosen_score": f'{chosen["S"]:.2f}',
        "chosen_median": f'{chosen["median_s"]:.1f}',
        "verdict": verdict,
        "ranking_note": ranking_note(leader, chosen),
        "failures_note": failures_note(folder, chosen, results[chosen["label"]]),
        "speed_note": speed_note(results, chosen, others),
        "video_block": video_block(),
        "report_button": report_button(),
        **csp_section(),
        **holdout_section(),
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


def main(folder: Path) -> None:
    fields = build(folder)
    page = Template(TEMPLATE.read_text(encoding="utf-8")).substitute(fields)
    (DOCS / "index.html").write_text(page, encoding="utf-8")
    # GitHub Pages: serve files as they are (no Jekyll, so report.md is not rendered).
    (DOCS / ".nojekyll").write_text("", encoding="utf-8")
    print(f"wrote {DOCS / 'index.html'} (chosen: {fields['chosen_model']}, "
          f"{fields['chosen_cr']} {fields['chosen_ci']})")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("name the results folder, e.g. eval/results/final")
    main(Path(sys.argv[1]))
