"""Summarize eval/results/*.jsonl: c/R with a Wilson 95% interval per model and category,
requests per question (M), failure classes, and a dot-and-interval chart (SVG).

    python -m eval.report                       # eval/results/*.jsonl (development runs)
    python -m eval.report eval/results/final    # the frozen version

Writes summary.md, failures.md and accuracy.svg into the folder. Three measures, fixed before the
final run. Every question is planned to run PLANNED_RUNS times:
- primary: run 1 of every question, c/63 with a Wilson interval (independent questions). The
  table by question type and the chart use this measure only;
- stability: questions that passed in all planned runs, with a Wilson interval;
- descriptive: all runs together, c/189. Runs of one question are not independent, so its
  interval comes from a bootstrap that resamples whole questions, not from Wilson.
The last two count only questions whose planned runs were all graded; the others are listed as
missing, never counted as passed or failed. Which model is better is read from the overlap of the
primary Wilson intervals (guidelines, section 7); the paired bootstrap of the differences, over
the questions both models completed, is supplementary.

Provider errors (429 etc.) are not graded, so they are left out of R and counted apart, but their
requests are part of the budget: that table counts every saved attempt.
Standard library only (no plotting dependency): the chart is written as SVG by hand.
"""

from __future__ import annotations

import csv
import json
import random
import sys
from collections import Counter, defaultdict
from math import sqrt
from pathlib import Path

from eval.grading import load_questions
from eval.run_eval import RESULTS_DIR

PLANNED_RUNS = 3
READER_FILE = "reader_classes.csv"  # label,id,run,class: verdicts of a person, if any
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
     ("not_called:", "no_overrides", "no_override_for:", "extra_override:")),
    ("missing_tool", "did not call the needed tool", 
     ("called:", "called_any", "validated_after_solve:")),
    ("wrong_state", "tools called but the schedule / availability is wrong",
     ("override:", "valid_week:", "unchanged_week:", "assigned:", "not_assigned:",
      "solve_status:", "valid_from_today:", "past_unchanged")),
    ("answer_facts", "state right, answer missing a fact or leaking text",
     ("answer_", "empty_answer")),
]
# The four classes of the guidelines (section 7), in the order the agent goes through them: a run
# with several faults gets the first one that applies. "review": the checks cannot tell which.
COURSE_CLASSES = {"no_tool": "did not call the tool", "wrong_tool": "called the wrong tool",
                  "wrong_argument": "wrong argument", "made_up": "made up the answer",
                  "review": "needs a reader"}
_MADE_UP = ("answer_people:", "answer_wrong_name:", "answer_wrong_weekday:",
            "answer_unbacked_valid", "answer_denies_update", "answer_claims_approved",
            "answer_not_done:", "answer_not_claimed:")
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


def load_attempts(results_dir: Path = RESULTS_DIR) -> dict[str, list[dict]]:
    """label -> every saved line: also provider errors and the attempts that were repeated."""
    out: dict[str, list[dict]] = {}
    for path in sorted(results_dir.glob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                out.setdefault(r["label"], []).append(r)
    return out


def load_results(results_dir: Path = RESULTS_DIR) -> dict[str, list[dict]]:
    """label -> one record per (id, run): the latest graded one, else the latest attempt."""
    out = {}
    for label, lines in load_attempts(results_dir).items():
        best: dict[tuple, dict] = {}
        for r in lines:
            key = (r["id"], r["run"])
            if r["correct"] is not None or key not in best or best[key]["correct"] is None:
                best[key] = r
        out[label] = list(best.values())
    return out


def by_question(records: list[dict]) -> dict[str, dict[int, bool]]:
    """question id -> {run: verdict} of its graded runs."""
    out: dict[str, dict[int, bool]] = defaultdict(dict)
    for r in records:
        if r["correct"] is not None:
            out[r["id"]][r["run"]] = r["correct"]
    return dict(out)


def missing(records: list[dict], question_ids: list[str],
            planned: int = PLANNED_RUNS) -> list[tuple[str, int]]:
    """The planned (question, run) pairs that have no graded result yet."""
    have = by_question(records)
    return [(q, n) for q in question_ids for n in range(1, planned + 1)
            if n not in have.get(q, {})]


MEASURES = ("first_run", "every_run", "all_runs")


def question_scores(records: list[dict], measure: str,
                    planned: int = PLANNED_RUNS) -> dict[str, float]:
    """question id -> its score (0..1) under one measure. A question whose run 1 was never
    graded (provider error) has no first_run score, rather than borrowing another run; one with
    a planned run missing has no score in the other two."""
    runs = by_question(records)
    if measure == "first_run":
        return {q: float(v[1]) for q, v in runs.items() if 1 in v}
    wanted = range(1, planned + 1)
    whole = {q: [v[n] for n in wanted] for q, v in runs.items() if all(n in v for n in wanted)}
    pick = all if measure == "every_run" else (lambda v: sum(v) / len(v))
    return {q: float(pick(v)) for q, v in whole.items()}


def bootstrap(values: list[float], n: int = 10_000, seed: int = 0) -> tuple[float, float]:
    """95% percentile interval of the mean, resampling whole questions."""
    if not values:
        return 0.0, 1.0
    rng = random.Random(seed)
    means = sorted(sum(rng.choices(values, k=len(values))) / len(values) for _ in range(n))
    return means[int(0.025 * n)], means[int(0.975 * n) - 1]


def measures(records: list[dict], planned: int = PLANNED_RUNS) -> dict:
    """The three measures of one model: {name: {"c", "R", "ci"}}."""
    out = {}
    for name in ("first_run", "every_run"):
        scores = question_scores(records, name, planned)
        c = int(sum(scores.values()))
        out[name] = {"c": c, "R": len(scores), "ci": wilson(c, len(scores))}
    scores = question_scores(records, "all_runs", planned)
    out["all_runs"] = {"c": round(planned * sum(scores.values())), "R": planned * len(scores),
                       "ci": bootstrap(list(scores.values()))}
    return out


def difference(a: list[dict], b: list[dict],
               measure: str) -> tuple[float, tuple[float, float], int]:
    """Model a minus model b on the questions both have a score for, its paired bootstrap
    interval, and how many questions that is."""
    sa, sb = question_scores(a, measure), question_scores(b, measure)
    diffs = [sa[q] - sb[q] for q in sorted(sa.keys() & sb.keys())]
    return (sum(diffs) / len(diffs) if diffs else 0.0), bootstrap(diffs), len(diffs)


def measures_markdown(results: dict[str, list[dict]],
                      question_ids: list[str] | None = None) -> list[str]:
    """The three measures. With `question_ids` (the full set), models are compared only when no
    planned run is missing."""
    cell = lambda m: (f"{m['c']}/{m['R']} [{m['ci'][0]:.2f}, {m['ci'][1]:.2f}]"  # noqa: E731
                      if m["R"] else "–")
    gaps = {label: missing(recs, question_ids or []) for label, recs in results.items()}
    out = []
    if any(gaps.values()):
        out += ["**INCOMPLETE, not a final comparison.** Planned runs without a graded result:",
                ""]
        for label, gap in gaps.items():
            if gap:
                questions = sorted({q for q, _ in gap})
                errors = sum(r["correct"] is None for r in results[label])
                out.append(f"- {label}: {len(gap)} runs of {len(questions)} questions, "
                           f"{errors} of them ended in a provider error "
                           f"({', '.join(questions[:12])}{', …' if len(questions) > 12 else ''})")
        out.append("")
    out += ["| model | run 1 (primary, Wilson) | passed all "
            f"{PLANNED_RUNS} runs (stability, Wilson) "
            "| all runs (descriptive, bootstrap by question) |", "|---|---|---|---|"]
    for label, recs in results.items():
        m = measures(recs)
        out.append(f"| {label} | " + " | ".join(cell(m[k]) for k in MEASURES) + " |")
    labels = list(results)
    if len(labels) == 2 and not any(gaps.values()):
        a, b = labels
        cells = []
        for k in MEASURES:
            d, (lo, hi), n = difference(results[a], results[b], k)
            cells.append(f"{100 * d:+.1f} pp [{100 * lo:+.1f}, {100 * hi:+.1f}], {n} questions"
                         if n else "–")
        out.append(f"| {a} minus {b} (paired bootstrap) | " + " | ".join(cells) + " |")
        (lo_a, hi_a), (lo_b, hi_b) = (measures(results[x])["first_run"]["ci"] for x in labels)
        overlap = lo_a <= hi_b and lo_b <= hi_a
        out += ["", "The Wilson intervals of the primary measure " + (
            "overlap: this set cannot tell which model is more accurate." if overlap
            else "do not overlap: the difference is clear.")]
    return [*out, ""]


def failure_class(rec: dict) -> str:
    failed = list(rec["failed"])
    if rec.get("error_kind") in ("max_steps", "model_error"):
        failed.insert(0, "agent_error")
    for key, _, prefixes in FAILURE_CLASSES:
        if any(f.startswith(prefixes) for f in failed):
            return key
    return "other"


def course_class(rec: dict, question: dict) -> str:
    """The guidelines' class that the failed checks point to (a suggestion for the reader)."""
    called = [t["name"] for t in rec["tool_calls"]]
    expected = {c[0] for turn in question["oracle"] for c in turn["calls"]} | {"get_week"}
    found = set()

    def needed(tool: str) -> None:
        if tool in called:
            found.add("wrong_argument")
        elif set(called) - expected:
            found.add("wrong_tool")
        else:
            found.add("no_tool")

    for f in rec["failed"]:
        kind, _, rest = f.partition(":")
        if kind == "called":
            needed(rest)
        elif kind == "called_any":
            for tool in {s["tool"] for s in question["checks"]["called_any"]}:
                needed(tool)
        elif kind == "validated_after_solve":
            found.add("no_tool")
        elif kind == "solve_status" and "solve_schedule" not in called:
            needed("solve_schedule")
        elif kind in ("not_called", "no_overrides", "no_override_for"):
            found.add("wrong_tool")
        elif kind in ("override", "extra_override"):
            needed("update_availability")
        elif kind in ("assigned", "not_assigned"):
            needed("solve_schedule")
        elif f.startswith(_MADE_UP):
            found.add("made_up")
    return next((c for c in COURSE_CLASSES if c in found), "review")


def reader_classes(folder: Path) -> dict[tuple[str, str, int], str]:
    """What a person decided after reading, from READER_FILE. It wins over course_class()."""
    path = folder / READER_FILE
    if not path.exists():
        return {}
    with path.open(encoding="utf-8", newline="") as f:
        out = {(r["label"], r["id"], int(r["run"])): r["class"] for r in csv.DictReader(f)}
    if unknown := set(out.values()) - set(COURSE_CLASSES):
        raise ValueError(f"unknown classes in {path}: {sorted(unknown)}")
    return out


def failures_markdown(results: dict[str, list[dict]], questions: dict[str, dict],
                      read: dict[tuple[str, str, int], str]) -> str:
    """Every failed run with what is needed to judge it. Provider errors are not failures."""
    out = ["# Failed runs", "",
           "The class is suggested from the failed checks; a reader's decision goes into "
           f"`{READER_FILE}` (label,id,run,class) and replaces it. A run with several faults gets "
           "the first class in this order: " + ", ".join(COURSE_CLASSES) + ".", ""]
    for label, recs in results.items():
        failed = [r for r in recs if r["correct"] is False]
        by = {(r["id"], r["run"]): read.get((label, r["id"], r["run"]))
              or course_class(r, questions[r["id"]]) for r in failed}
        count = Counter(by.values())
        out += [f"## {label}", "", f"{len(failed)} failed runs: " + (", ".join(
            f"{name} {count[c]}" for c, name in COURSE_CLASSES.items() if count[c]) or "none")
            + ".", ""]
        for r in failed:
            key = (r["id"], r["run"])
            who = "reader" if (label, *key) in read else "suggested"
            out += [f"### {r['id']} run {r['run']}: {COURSE_CLASSES[by[key]]} ({who})", "",
                    f"- question: {' / '.join(questions[r['id']]['turns'])}",
                    f"- failed checks: {', '.join(r['failed'])}"
                    + (f"; {r['error_kind']}" if r["error_kind"] else "")]
            for t in r["tool_calls"]:
                got = t.get("result_error") or t.get("status") or "ok"
                out.append(f"- {t['name']} {json.dumps(t['arguments'], ensure_ascii=False)} "
                           f"-> {got}")
            answer = ((r["answers"] or [""])[-1] or "(no answer)").strip()
            out += ["", *(f"> {line}" for line in answer.splitlines()), ""]
    return "\n".join(out)


def summarize(records: list[dict]) -> dict:
    """Accuracy per category and question type on run 1 (the primary measure); requests per
    question, failures and provider errors over all the runs."""
    graded = [r for r in records if r["correct"] is not None]
    members = {cat: (cat,) for cat in CATEGORIES} | QUESTION_TYPES | {"all": tuple(CATEGORIES)}
    rows = {}
    for name, cats in members.items():
        recs = [r for r in graded if r["category"] in cats]
        first = [r for r in recs if r["run"] == 1]
        c, n = sum(r["correct"] for r in first), len(first)
        rows[name] = {"c": c, "R": n, "p": c / n if n else None, "ci": wilson(c, n),
                      "mean_M": sum(r["requests"] for r in recs) / len(recs) if recs else None}
    return {
        "rows": rows,
        "provider_errors": Counter(r["error_kind"] for r in records if r["correct"] is None),
        "failures": Counter(failure_class(r) for r in graded if not r["correct"]),
        "failed_ids": sorted({r["id"] for r in graded if not r["correct"]}),
    }


def budget(attempts: list[dict]) -> dict:
    """Requests we sent, from every saved attempt. What the provider charges to the quota may
    differ: it does not say whether a refused request counts."""
    graded = [r for r in attempts if r["correct"] is not None]
    sent = sum(r["requests"] for r in graded)
    errors = Counter(r["error_kind"] for r in attempts if r["correct"] is None)
    return {"attempts": len(attempts), "graded": len(graded),
            "rate_limit": errors.pop("rate_limit", 0), "connection": errors.pop("connection", 0),
            "other_errors": sum(errors.values()),
            "requests": sum(r["requests"] for r in attempts), "requests_graded": sent,
            "mean_M": sent / len(graded) if graded else None}


def budget_markdown(attempts: dict[str, list[dict]]) -> list[str]:
    out = ["| model | attempts | graded | 429 | connection | other provider errors | requests sent "
           "| of them in graded runs | M (requests per graded run) |",
           "|---|---|---|---|---|---|---|---|---|"]
    for label, recs in attempts.items():
        b = budget(recs)
        m = f"{b['mean_M']:.2f}" if b["mean_M"] is not None else "–"
        out.append(f"| {label} | {b['attempts']} | {b['graded']} | {b['rate_limit']} | "
                   f"{b['connection']} | {b['other_errors']} | {b['requests']} | "
                   f"{b['requests_graded']} | {m} |")
    return [*out, ""]


def markdown(results: dict[str, list[dict]], question_ids: list[str],
             attempts: dict[str, list[dict]] | None = None) -> str:
    out = ["# Evaluation summary", "",
           f"{len(question_ids)} questions, {PLANNED_RUNS} planned runs each. c/R counts graded "
           "runs only; provider errors (429, connection) are listed apart. All intervals 95%.",
           "", "## Primary measure by question type (run 1 of every question)", "",
           "| model | c/R | Wilson 95% | " + " | ".join(
               f"{t} ({', '.join(c)})" for t, c in QUESTION_TYPES.items()) + " |",
           "|---|---|---|" + "---|" * len(QUESTION_TYPES)]
    for label, recs in results.items():
        rows = summarize(recs)["rows"]
        a = rows["all"]
        ci = f"[{a['ci'][0]:.2f}, {a['ci'][1]:.2f}]" if a["R"] else "–"
        out.append(f"| {label} | {a['c']}/{a['R']} | {ci} | " + " | ".join(
            f"{rows[t]['c']}/{rows[t]['R']}" for t in QUESTION_TYPES) + " |")
    out += ["", "## The three measures", "", *measures_markdown(results, question_ids),
            "## Requests (every saved attempt)", "", *budget_markdown(attempts or results)]
    for label, recs in results.items():
        s = summarize(recs)
        out += [f"## {label}: categories (run 1)", "",
                "| category | c/R | accuracy | Wilson 95% | mean M (all runs) |",
                "|---|---|---|---|---|"]
        for cat in CATEGORIES:
            r = s["rows"][cat]
            if r["R"]:
                out.append(f"| {cat} | {r['c']}/{r['R']} | {r['p']:.0%} | "
                           f"{r['ci'][0]:.0%}–{r['ci'][1]:.0%} | {r['mean_M']:.2f} |")
            else:
                out.append(f"| {cat} | 0/0 | – | – | – |")
        if s["failures"]:
            names = {k: d for k, d, _ in FAILURE_CLASSES}
            out += ["", "Failed checks over all runs (the guidelines' classes are in failures.md):"]
            out += [f"- {k} ({names.get(k, k)}): {n}" for k, n in s["failures"].most_common()]
            out.append(f"- failed question ids: {', '.join(s['failed_ids'])}")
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
         'Accuracy by category, run 1 (dot = c/R, line = Wilson 95%)</text>']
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


def main(folder: Path = RESULTS_DIR) -> None:
    results = load_results(folder)
    if not results:
        print("no results yet in", folder)
        return
    questions = {q["id"]: q for q in load_questions()}
    md = markdown(results, list(questions), load_attempts(folder))
    (folder / "failures.md").write_text(
        failures_markdown(results, questions, reader_classes(folder)), encoding="utf-8")
    (folder / "summary.md").write_text(md, encoding="utf-8")
    (folder / "accuracy.svg").write_text(svg_chart(results), encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else RESULTS_DIR)
