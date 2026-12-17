"""Summarize eval/results/*.jsonl: c/R with a Wilson 95% interval per model and category,
requests per question (M), failure classes, and a dot-and-interval chart (SVG).

    python -m eval.report            # writes eval/results/summary.md and accuracy.svg

Provider errors (429 etc.) are not graded, so they are left out of R and counted apart.
Standard library only (no plotting dependency): the chart is written as SVG by hand.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from math import sqrt
from pathlib import Path

from eval.grading import load_questions
from eval.run_eval import RESULTS_DIR

CATEGORIES = ["lookup", "update", "pin", "validate", "ambiguous", "infeasible",
              "out_of_scope", "injection", "robustness", "disruption"]
# The three question types of the report table (guidelines section 8, part 4).
QUESTION_TYPES = {
    "regular": ("lookup", "update", "pin", "validate"),
    "edge": ("infeasible", "ambiguous", "robustness", "disruption"),
    "no_answer": ("out_of_scope", "injection"),
}
assert sorted(c for cs in QUESTION_TYPES.values() for c in cs) == sorted(CATEGORIES)
# Ordered: a failed run is put in the first class that matches one of its failed checks.
FAILURE_CLASSES = [
    ("agent_error", "max_steps / model error", ("agent_error",)),
    ("acted_wrongly", "wrote when it should not (guessed a name, obeyed an injection)",
     ("not_called:", "no_overrides", "no_override_for:")),
    ("missing_tool", "did not call the needed tool", ("called:", "called_any")),
    ("wrong_state", "tools called but the schedule / availability is wrong",
     ("override:", "valid_week:", "unchanged_week:", "assigned:", "not_assigned:",
      "solve_status:", "valid_from_today:", "past_unchanged")),
    ("answer_facts", "state right, answer missing a fact or leaking text",
     ("answer_", "empty_answer")),
]
SERIES = ["#2a78d6", "#eb6834"]  # categorical slots 1-2 of the validated reference palette


def wilson(c: int, r: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval (same formula as the course notebook, lesson 5)."""
    if r == 0:
        return 0.0, 1.0
    p = c / r
    d = 1 + z**2 / r
    mid = (p + z**2 / (2 * r)) / d
    half = z * sqrt(p * (1 - p) / r + z**2 / (4 * r**2)) / d
    return max(0.0, mid - half), min(1.0, mid + half)


def load_results(results_dir: Path = RESULTS_DIR) -> dict[str, list[dict]]:
    """label -> records. The latest record wins for a repeated (id, run)."""
    out: dict[str, list[dict]] = {}
    for path in sorted(results_dir.glob("*.jsonl")):
        latest: dict[tuple, dict] = {}
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                latest[(r["id"], r["run"])] = r
        if latest:
            out[next(iter(latest.values()))["label"]] = list(latest.values())
    return out


def failure_class(rec: dict) -> str:
    failed = list(rec["failed"])
    if rec.get("error_kind") in ("max_steps", "model_error"):
        failed.insert(0, "agent_error")
    for key, _, prefixes in FAILURE_CLASSES:
        if any(f.startswith(prefixes) for f in failed):
            return key
    return "other"


def summarize(records: list[dict]) -> dict:
    graded = [r for r in records if r["correct"] is not None]
    by_cat: dict[str, list[dict]] = defaultdict(list)
    for r in graded:
        by_cat[r["category"]].append(r)
    groups = {cat: by_cat.get(cat, []) for cat in CATEGORIES}
    groups.update({t: [r for c in cats for r in by_cat.get(c, [])]
                   for t, cats in QUESTION_TYPES.items()})
    groups["all"] = graded
    rows = {}
    for cat, recs in groups.items():
        c, n = sum(r["correct"] for r in recs), len(recs)
        rows[cat] = {"c": c, "R": n, "p": c / n if n else None, "ci": wilson(c, n),
                     "mean_M": sum(r["requests"] for r in recs) / n if n else None}
    return {
        "rows": rows,
        "provider_errors": Counter(r["error_kind"] for r in records if r["correct"] is None),
        "failures": Counter(failure_class(r) for r in graded if not r["correct"]),
        "requests_total": sum(r["requests"] for r in records),
        "failed_ids": sorted({r["id"] for r in graded if not r["correct"]}),
    }


def markdown(results: dict[str, list[dict]], n_questions: int) -> str:
    out = ["# Evaluation summary", "",
           f"{n_questions} questions. c/R counts graded runs only; provider errors (429, "
           "connection) are listed apart. Interval: Wilson 95%. M = model requests per question.",
           "", "## Comparison (report table)", "",
           "| model | c/R | Wilson 95% | " + " | ".join(
               f"{t} ({', '.join(c)})" for t, c in QUESTION_TYPES.items()) + " |",
           "|---|---|---|" + "---|" * len(QUESTION_TYPES)]
    for label, recs in results.items():
        rows = summarize(recs)["rows"]
        a = rows["all"]
        ci = f"[{a['ci'][0]:.2f}, {a['ci'][1]:.2f}]" if a["R"] else "–"
        out.append(f"| {label} | {a['c']}/{a['R']} | {ci} | " + " | ".join(
            f"{rows[t]['c']}/{rows[t]['R']}" for t in QUESTION_TYPES) + " |")
    out.append("")
    for label, recs in results.items():
        s = summarize(recs)
        a = s["rows"]["all"]
        out += [f"## {label}", "",
                f"Overall **{a['c']}/{a['R']}** = {a['p']:.0%} "
                f"(95% CI {a['ci'][0]:.0%}–{a['ci'][1]:.0%}), mean M = {a['mean_M']:.2f}, "
                f"total requests = {s['requests_total']}."
                if a["R"] else "No graded runs yet.", "",
                "| category | c/R | accuracy | Wilson 95% | mean M |", "|---|---|---|---|---|"]
        for cat in CATEGORIES:
            r = s["rows"][cat]
            if r["R"]:
                out.append(f"| {cat} | {r['c']}/{r['R']} | {r['p']:.0%} | "
                           f"{r['ci'][0]:.0%}–{r['ci'][1]:.0%} | {r['mean_M']:.2f} |")
            else:
                out.append(f"| {cat} | 0/0 | – | – | – |")
        if s["failures"]:
            names = {k: d for k, d, _ in FAILURE_CLASSES}
            out += ["", "Failure classes:"] + [f"- {k} ({names.get(k, k)}): {n}"
                                               for k, n in s["failures"].most_common()]
            out.append(f"- failed question ids: {', '.join(s['failed_ids'])}")
        if s["provider_errors"]:
            out.append(f"\nProvider errors (not graded): {dict(s['provider_errors'])}")
        out.append("")
    return "\n".join(out)


def svg_chart(results: dict[str, list[dict]]) -> str:
    """Horizontal dot-and-interval chart: one row per category, one dot per model."""
    labels = list(results)[:len(SERIES)]
    summaries = {lb: summarize(results[lb])["rows"] for lb in labels}
    cats = [*CATEGORIES, "all"]
    left, right, top, row_h = 150, 30, 64, 30
    plot_w = 420
    width = left + plot_w + right
    height = top + row_h * len(cats) + 40
    x = lambda p: left + p * plot_w  # noqa: E731
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
         f'viewBox="0 0 {width} {height}" font-family="Helvetica, Arial, sans-serif" '
         'font-size="12">',
         f'<rect width="{width}" height="{height}" fill="#fcfcfb"/>',
         f'<text x="{left}" y="20" font-size="14" font-weight="600" fill="#0b0b0b">'
         'Accuracy by question type (dot = c/R, line = Wilson 95%)</text>']
    # legend
    lx = left
    for i, lb in enumerate(labels):
        o.append(f'<circle cx="{lx + 5}" cy="38" r="5" fill="{SERIES[i]}"/>'
                 f'<text x="{lx + 14}" y="42" fill="#52514e">{lb}</text>')
        lx += 14 + 7 * len(lb) + 24
    # grid + axis
    for t in (0, 0.25, 0.5, 0.75, 1.0):
        o.append(f'<line x1="{x(t)}" x2="{x(t)}" y1="{top - 6}" y2="{top + row_h * len(cats)}" '
                 'stroke="#e4e3df" stroke-width="1"/>'
                 f'<text x="{x(t)}" y="{top + row_h * len(cats) + 16}" text-anchor="middle" '
                 f'fill="#52514e">{t:.0%}</text>')
    for j, cat in enumerate(cats):
        cy = top + row_h * j + row_h / 2
        if cat == "all":
            o.append(f'<line x1="10" x2="{width - right}" y1="{cy - row_h / 2}" '
                     f'y2="{cy - row_h / 2}" stroke="#c3c2b7"/>')
        name = "overall" if cat == "all" else cat
        weight = ' font-weight="600"' if cat == "all" else ""
        o.append(f'<text x="{left - 10}" y="{cy + 4}" text-anchor="end" fill="#0b0b0b"'
                 f'{weight}>{name}</text>')
        for i, lb in enumerate(labels):
            r = summaries[lb][cat]
            if not r["R"]:
                continue
            yy = cy + (i - (len(labels) - 1) / 2) * 9
            lo, hi = r["ci"]
            o.append(f'<line x1="{x(lo):.1f}" x2="{x(hi):.1f}" y1="{yy}" y2="{yy}" '
                     f'stroke="{SERIES[i]}" stroke-width="2" stroke-linecap="round"/>'
                     f'<circle cx="{x(r["p"]):.1f}" cy="{yy}" r="4.5" fill="{SERIES[i]}" '
                     f'stroke="#fcfcfb" stroke-width="2"><title>{lb} · {name}: '
                     f'{r["c"]}/{r["R"]} = {r["p"]:.0%} (95% CI {lo:.0%}–{hi:.0%})</title>'
                     '</circle>')
    o.append("</svg>")
    return "\n".join(o)


def main() -> None:
    results = load_results()
    if not results:
        print("no results yet in", RESULTS_DIR)
        return
    md = markdown(results, len(load_questions()))
    (RESULTS_DIR / "summary.md").write_text(md, encoding="utf-8")
    (RESULTS_DIR / "accuracy.svg").write_text(svg_chart(results), encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
