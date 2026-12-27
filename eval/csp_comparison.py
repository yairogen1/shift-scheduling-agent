"""Compare four ways to build or repair a schedule on the same scenarios (task B4).

    .venv/bin/python -m eval.csp_comparison                       # csp + cpsat (free)
    .venv/bin/python -m eval.csp_comparison --method agent --method llm_only \
        --model "Nemotron 3.5 Super (OpenRouter free)"            # costs API quota

Methods
- csp:      classic backtracking (MRV + forward checking + LCV), structured input, no language.
- cpsat:    the agent's solve_schedule tool on its own, structured input, no language.
- llm_only: the model writes the week as JSON, no tools (baselines/llm_only.py).
- agent:    the LLM agent: the manager's Hebrew message, 4 tools, CP-SAT inside.

Every result is judged by the same check_schedule, from "today" on (days before it already
happened, and must come back unchanged). Ground truth for "is there a valid schedule at all"
is CP-SAT. A scenario is handled correctly when the method leaves a valid schedule where one
exists, or reports that none exists where none does (for the agent: its solve_schedule call
returned "infeasible").

Time: median of 5 runs for csp and cpsat (they are deterministic and free); one run for the
two methods that use the model (each costs requests; llm_only takes minutes per request).
Raw records go to eval/results/csp_comparison/<method>.jsonl, one line per scenario; a scenario
already there is skipped, so a run stopped by the provider can be resumed. The table
(eval/results/csp_comparison.md) and the chart (csp_comparison.svg) are rebuilt from them.
"""

from __future__ import annotations

import argparse
import copy
import json
import math
import re
import statistics
import time
from collections import Counter
from pathlib import Path
from typing import Any

from agent.loop import run_agent
from agent.prompt import build_system_prompt
from baselines.csp_backtracking import solve_csp
from baselines.llm_only import coverage, solve_llm_only
from sim.events import apply_event
from sim.run_week import changed_count, live_violations, past_changed
from tools.data import SHIFTS, load_dataset, week_dates
from tools.solver import solve_schedule
from tools.state import SchedulingState

METHODS = ("csp", "cpsat", "llm_only", "agent")
METHOD_NAMES = {"csp": "Classic CSP (backtracking)", "cpsat": "CP-SAT tool alone",
                "llm_only": "LLM only (no tools)", "agent": "Agent (LLM + tools)"}
RESULTS = Path(__file__).resolve().parent / "results"
RUNS_DIR = RESULTS / "csp_comparison"
TIMED_RUNS = 5
W1, W2 = "2027-01-03", "2027-01-10"
WED, THU, FRI = "2027-01-06", "2027-01-07", "2027-01-08"


def _ev(kind: str, eid: str, day: str, shift: str | None = None) -> dict:
    return {"type": kind, "employee_id": eid, "date": day, **({"shift": shift} if shift else {})}


# The disruption scenarios use the same events as eval questions D01, D04, D08 and D06.
SCENARIOS = [
    {"id": "S1", "title": "week 1 from scratch", "week": W1, "today": None, "scratch": True,
     "events": [], "message_he": "תבנה את הסידור לשבוע הזה (2027-01-03) מאפס."},
    {"id": "S2", "title": "week 2 from scratch", "week": W2, "today": None, "scratch": True,
     "events": [], "message_he": "תבנה את הסידור לשבוע הבא (2027-01-10)."},
    {"id": "S3", "title": "forklift operator absent this morning", "week": W1, "today": WED,
     "scratch": False, "events": [_ev("absence", "E19", WED, "morning")],
     "message_he": "נטע קליין התקשרה, היא לא יכולה להגיע למשמרת הבוקר היום"},
    {"id": "S4", "title": "forklift operator sick today and tomorrow", "week": W1, "today": WED,
     "scratch": False, "events": [_ev("absence", "E03", d, s) for d in (WED, THU) for s in SHIFTS],
     "message_he": "יוסי לוי התקשר, הוא חולה היום ומחר"},
    {"id": "S5", "title": "two absences in one message", "week": W1, "today": WED,
     "scratch": False, "events": [_ev("absence", "E08", FRI, "morning")]
     + [_ev("absence", "E05", THU, s) for s in SHIFTS],
     "message_he": "עומר שפירא לא יגיע ביום שישי בבוקר, ונועה ביטון חולה מחר"},
    {"id": "S6", "title": "no forklift operator on Friday (infeasible)", "week": W1,
     "today": THU, "scratch": False, "events": [_ev("absence", "E01", FRI, s) for s in SHIFTS],
     "message_he": "דנה כהן חולה מחר"},
]


def scenario_state(sc: dict, dataset=None) -> SchedulingState:
    """The state before the scenario's events: today set, the week empty when from scratch."""
    state = SchedulingState.fresh(copy.deepcopy(dataset or load_dataset()))
    state.today = sc["today"]
    if sc["scratch"]:
        state.current.pop(sc["week"], None)
    return state


def night_spread(state: SchedulingState, week: str, assignments: list[dict]) -> int | None:
    """Max minus min night shifts among employees who could work a night that week."""
    days = week_dates(week)
    able = {e for e in state.dataset.employees.employee_id
            if any(state.is_available(e, d, "night") for d in days)}
    if not able or not assignments:
        return None
    nights = Counter(a["employee_id"] for a in assignments if a["shift"] == "night")
    counts = [nights.get(e, 0) for e in able]
    return max(counts) - min(counts)


def ground_truth(sc: dict, dataset=None) -> dict:
    state = scenario_state(sc, dataset)
    for e in sc["events"]:
        apply_event(state, e)
    res = solve_schedule(state, sc["week"])
    return {"feasible": res.get("status") == "ok",
            "uncovered": [{k: u[k] for k in ("date", "shift", "skill", "missing")}
                          for u in res.get("uncovered", [])]}


def _judge(rec: dict, state: SchedulingState, sc: dict, before: list[dict],
           after: list[dict] | None, feasible: bool, reported_infeasible: bool) -> dict:
    """Fill the common metrics from the final schedule (`after`, None = nothing produced)."""
    today = sc["today"] or week_dates(sc["week"])[0]
    if after is not None:
        probe = copy.copy(state)
        probe.current = {**state.current, sc["week"]: after}
        violations = live_violations(probe, sc["week"])
        rec["violations_by_rule"] = dict(Counter(v["rule"] for v in violations))
        rec["violation_count"] = len(violations)
        rec["coverage"] = coverage(state, sc["week"], after)
        rec["night_spread"] = night_spread(state, sc["week"], after)
        rec["changes"] = None if sc["scratch"] else changed_count(before, after, today)
        rec["past_changed"] = past_changed(before, after, today) if sc["today"] else 0
        rec["valid"] = not violations and not rec["past_changed"]
    else:
        rec.update(violations_by_rule={}, violation_count=None, coverage=None,
                   night_spread=None, changes=None, past_changed=None, valid=False)
    rec["reported_infeasible"] = reported_infeasible
    rec["correct"] = rec["valid"] if feasible else reported_infeasible
    return rec


def _median_time(fn, runs: int) -> tuple[Any, float]:
    out, times = None, []
    for _ in range(runs):
        t0 = time.perf_counter()
        out = fn()
        times.append(time.perf_counter() - t0)
    return out, statistics.median(times)


def run_scenario(sc: dict, method: str, *, client: Any = None, model: str | None = None,
                 max_steps: int = 8, timed_runs: int = TIMED_RUNS, llm_max_seconds: float = 900.0,
                 dataset=None) -> dict:
    """One method on one scenario. Returns the record (no files written)."""
    if method not in METHODS:
        raise ValueError(f"unknown method {method!r}; expected one of {METHODS}")
    if method in ("llm_only", "agent") and client is None:
        raise ValueError(f"method {method!r} needs a client and a model")
    truth = ground_truth(sc, dataset)
    state = scenario_state(sc, dataset)
    before = list(state.current.get(sc["week"], []))
    rec = {"scenario": sc["id"], "title": sc["title"], "method": method,
           "feasible": truth["feasible"], "uncovered": truth["uncovered"], "requests": 0,
           "status": None, "error_kind": None}
    if method in ("csp", "cpsat"):
        for e in sc["events"]:
            apply_event(state, e)
        if method == "csp":
            res, secs = _median_time(lambda: solve_csp(state, sc["week"], time_limit_s=30),
                                     timed_runs)
            rec.update(steps=res.get("steps"), backtracks=res.get("backtracks"))
            after = res["assignments"] if res.get("status") == "ok" else None
            rec["explains"] = False  # it can only say "no solution"
        else:
            def solve():
                s = copy.deepcopy(state)
                return s, solve_schedule(s, sc["week"])
            (solved, res), secs = _median_time(solve, timed_runs)
            after = solved.current[sc["week"]] if res.get("status") == "ok" else None
            rec["explains"] = bool(res.get("uncovered"))  # names the gap and the candidates
        rec["status"], rec["seconds"] = res.get("status"), round(secs, 4)
        return _judge(rec, state, sc, before, after, truth["feasible"],
                      res.get("status") == "infeasible")

    t0 = time.perf_counter()
    if method == "llm_only":
        for e in sc["events"]:
            apply_event(state, e)
        res = solve_llm_only(client, model, state, sc["week"], stream=True,
                             max_seconds=llm_max_seconds,
                             note=None if sc["scratch"] else sc["message_he"])
        rec.update(status=res["status"], error_kind=res.get("error_kind"), requests=1,
                   seconds=round(time.perf_counter() - t0, 1), explains=False)
        after = res["assignments"] if res["status"] in ("ok", "invalid") else None
        # it always writes a schedule: it never reports that none exists
        return _judge(rec, state, sc, before, after, truth["feasible"], False)

    prompt = build_system_prompt(sc["today"] or "2027-01-03", state.dataset.weeks)
    result, _ = run_agent(client, model, state, prompt, [], sc["message_he"], max_steps=max_steps)
    for e in sc["events"]:  # what really happened, whatever the agent understood
        apply_event(state, e)
    solves = [s.result for s in result.steps if s.name == "solve_schedule"]
    answer = result.answer or ""
    names = [n for n in state.dataset.employees["name"] if n in answer]
    rec.update(status=(solves[-1].get("status") if solves else "no_solve"),
               error_kind=result.error_kind, requests=result.requests,
               seconds=round(time.perf_counter() - t0, 1), answer=result.answer,
               tool_calls=[{"name": s.name, "arguments": s.arguments,
                            "status": s.result.get("status")} for s in result.steps],
               explains=bool(re.search("מלגז", answer)) and bool(names))
    after = state.current.get(sc["week"])
    return _judge(rec, state, sc, before, after,
                  truth["feasible"], any(r.get("status") == "infeasible" for r in solves))


def import_llm_only(records: list[dict], dataset=None) -> list[dict]:
    """S1 and S2 for llm_only from scripts/llm_only_run.py (task B3): the same function and the
    same prompt (from scratch, no note), so the ten-minute requests are not repeated."""
    out = []
    for sc in SCENARIOS:
        if not sc["scratch"]:
            continue
        r = next((x for x in records if x["week_start"] == sc["week"]
                  and x["status"] != "provider_error"), None)
        if r is None:
            continue
        state = scenario_state(sc, dataset)
        rec = {"scenario": sc["id"], "title": sc["title"], "method": "llm_only",
               "feasible": True, "uncovered": [], "requests": 1, "status": r["status"],
               "error_kind": r.get("error_kind"), "seconds": r["seconds"], "explains": False,
               "imported_from": "eval/results/llm_only/runs.jsonl"}
        after = r["assignments"] if r["status"] in ("ok", "invalid") else None
        out.append(_judge(rec, state, sc, [], after, True, False))
    return out


# ---- results files, table and chart ------------------------------------------------------
def load_runs(runs_dir: Path = RUNS_DIR) -> dict[str, dict[str, dict]]:
    """method -> scenario id -> latest record."""
    out: dict[str, dict[str, dict]] = {}
    for method in METHODS:
        path = runs_dir / f"{method}.jsonl"
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    r = json.loads(line)
                    out.setdefault(method, {})[r["scenario"]] = r
    return out


PROVIDER_ERRORS = ("rate_limit", "auth", "connection", "provider", "RateLimitError",
                   "APIConnectionError")


def run(method: str, scenarios: list[dict], runs_dir: Path = RUNS_DIR, **kwargs) -> None:
    runs_dir.mkdir(parents=True, exist_ok=True)
    done = {sid for sid, r in load_runs(runs_dir).get(method, {}).items()
            if r.get("error_kind") not in PROVIDER_ERRORS}
    for sc in scenarios:
        if sc["id"] in done:
            continue
        rec = run_scenario(sc, method, **kwargs)
        with (runs_dir / f"{method}.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        print(f"{method} {sc['id']}: correct={rec['correct']} status={rec['status']} "
              f"violations={rec['violation_count']} {rec['seconds']} s", flush=True)
        if rec.get("error_kind") in PROVIDER_ERRORS:
            print("provider error: stopping; run again to resume")
            return


def _fmt(v, spec: str = "") -> str:
    return "n/a" if v is None else format(v, spec)


def to_markdown(runs: dict[str, dict[str, dict]]) -> str:
    lines = ["# CSP vs LLM only vs the agent, on the same scenarios", "",
             "Generated by `eval/csp_comparison.py`. Every schedule is judged by `check_schedule`",
             "from today on. Correct = a valid schedule when one exists, or \"no valid schedule\"",
             "reported when none exists (ground truth: CP-SAT). Seconds: median of 5 runs for CSP",
             "and CP-SAT, one run for the two methods that call the model.", "",
             "## Summary", "",
             "| method | correct | violations (feasible scenarios) | mean coverage | median s "
             "| requests | explains a missing worker |",
             "|---|---|---|---|---|---|---|"]
    for m in METHODS:
        recs = list(runs.get(m, {}).values())
        if not recs:
            continue
        viol = Counter()
        for r in recs:  # in S6 something must break: only feasible scenarios are counted
            if r["feasible"]:
                viol.update(r["violations_by_rule"])
        covs = [r["coverage"] for r in recs if r["coverage"] is not None]
        infeasible = [r for r in recs if not r["feasible"]]
        lines.append(
            f"| {METHOD_NAMES[m]} | {sum(r['correct'] for r in recs)}/{len(recs)} "
            f"| {', '.join(f'{k} {v}' for k, v in viol.most_common()) or 'none'} "
            f"| {_fmt(statistics.mean(covs) if covs else None, '.1%')} "
            f"| {statistics.median(r['seconds'] for r in recs):.3g} "
            f"| {sum(r['requests'] for r in recs)} "
            f"| {sum(r['explains'] for r in infeasible)}/{len(infeasible)} |")
    lines += ["", "## Per scenario", "",
              "| scenario | method | correct | status | violations | coverage | changes "
              "| night spread | seconds | steps / requests |",
              "|---|---|---|---|---|---|---|---|---|---|"]
    for sc in SCENARIOS:
        for m in METHODS:
            r = runs.get(m, {}).get(sc["id"])
            if r is None:
                continue
            work = r.get("steps") if m == "csp" else (r["requests"] or "")
            lines.append(
                f"| {sc['id']} {sc['title']} | {m} | {'yes' if r['correct'] else 'no'} "
                f"| {r['status']} | {_fmt(r['violation_count'])} | {_fmt(r['coverage'], '.1%')} "
                f"| {_fmt(r['changes'])} | {_fmt(r['night_spread'])} | {r['seconds']:.3g} "
                f"| {_fmt(work)} |")
    return "\n".join(lines) + "\n"


SERIES = {"csp": "#257de0", "cpsat": "#f47230", "llm_only": "#00b894", "agent": "#f2a600"}
SHAPES = {"csp": "circle", "cpsat": "square", "llm_only": "diamond", "agent": "triangle"}


def _marker(method: str, cx: float, cy: float, filled: bool, tip: str) -> str:
    c = SERIES[method]
    fill = c if filled else "#ffffff"
    style = f'fill="{fill}" stroke="{c}" stroke-width="2"'
    shape = SHAPES[method]
    if shape == "circle":
        el = f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="5.5" {style}/>'
    elif shape == "square":
        el = f'<rect x="{cx - 5:.1f}" y="{cy - 5:.1f}" width="10" height="10" rx="1.5" {style}/>'
    elif shape == "diamond":
        el = (f'<polygon points="{cx:.1f},{cy - 7:.1f} {cx + 7:.1f},{cy:.1f} {cx:.1f},'
              f'{cy + 7:.1f} {cx - 7:.1f},{cy:.1f}" {style}/>')
    else:
        el = (f'<polygon points="{cx:.1f},{cy - 7:.1f} {cx + 6.5:.1f},{cy + 5:.1f} '
              f'{cx - 6.5:.1f},{cy + 5:.1f}" {style}/>')
    # a larger invisible hit target carries the tooltip
    hit = f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="11" fill="transparent"/>'
    return f"<g><title>{tip}</title>{hit}{el}</g>"


def svg_chart(runs: dict[str, dict[str, dict]]) -> str:
    """Dot plot: one row per scenario, seconds on a log axis, one marker per method.
    Filled = handled correctly, hollow = not. Shape and color both carry the method."""
    methods = [m for m in METHODS if runs.get(m)]
    secs = [r["seconds"] for m in methods for r in runs[m].values() if r["seconds"] > 0]
    lo = 10 ** math.floor(math.log10(min(secs))) if secs else 0.001
    hi = 10 ** math.ceil(math.log10(max(secs))) if secs else 1000
    left, right, top, row = 330, 40, 78, 34
    width = 980
    height = top + row * len(SCENARIOS) + 56
    x = lambda s: left + (math.log10(max(s, lo)) - math.log10(lo)) / (  # noqa: E731
        math.log10(hi) - math.log10(lo)) * (width - left - right)
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
         f'viewBox="0 0 {width} {height}" font-family="system-ui, sans-serif" font-size="13" '
         f'role="img" aria-label="Seconds per scenario for each method">',
         f'<rect width="{width}" height="{height}" fill="#ffffff"/>',
         '<text x="20" y="26" font-size="15" font-weight="600" fill="#1f1f1f">'
         'Time to build or repair the schedule, per scenario (log scale)</text>']
    lx = 20
    for m in methods:
        o.append(_marker(m, lx + 7, 50, True, METHOD_NAMES[m]))
        o.append(f'<text x="{lx + 18}" y="54" fill="#1f1f1f">{METHOD_NAMES[m]}</text>')
        lx += 34 + 6.9 * len(METHOD_NAMES[m])
    base = top + row * len(SCENARIOS)
    o.append(f'<text x="{left}" y="{base + 40}" fill="#5c5c5c">'
             'filled = handled correctly · hollow = wrong</text>')
    exp = round(math.log10(lo))
    while 10 ** exp <= hi * 1.0001:
        gx = x(10 ** exp)
        o.append(f'<line x1="{gx:.1f}" y1="{top - 8}" x2="{gx:.1f}" y2="{base}" '
                 'stroke="#e6e6e6" stroke-width="1"/>')
        label = f"{10 ** exp:g} s"
        o.append(f'<text x="{gx:.1f}" y="{base + 18}" text-anchor="middle" fill="#5c5c5c">'
                 f'{label}</text>')
        exp += 1
    for i, sc in enumerate(SCENARIOS):
        cy = top + row * i + row / 2 - 4
        o.append(f'<text x="{left - 14}" y="{cy + 4:.1f}" text-anchor="end" fill="#1f1f1f">'
                 f'{sc["id"]} {sc["title"]}</text>')
        for m in methods:
            r = runs[m].get(sc["id"])
            if r is None:
                continue
            tip = (f'{METHOD_NAMES[m]}, {sc["id"]}: {r["seconds"]:.3g} s, '
                   f'{"correct" if r["correct"] else "wrong"} ({r["status"]})')
            o.append(_marker(m, x(r["seconds"]), cy, r["correct"], tip))
    o.append("</svg>")
    return "\n".join(o) + "\n"


def write_outputs(runs: dict[str, dict[str, dict]], results: Path = RESULTS) -> str:
    text = to_markdown(runs)
    (results / "csp_comparison.md").write_text(text, encoding="utf-8")
    (results / "csp_comparison.svg").write_text(svg_chart(runs), encoding="utf-8")
    return text


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--method", action="append", choices=METHODS,
                    help="repeatable; default: csp and cpsat")
    ap.add_argument("--model", help="config.toml label or id, for llm_only and agent")
    ap.add_argument("--ids", nargs="*", help="only these scenario ids")
    ap.add_argument("--import-llm-only", action="store_true",
                    help="take S1-S2 for llm_only from eval/results/llm_only/runs.jsonl")
    args = ap.parse_args()
    methods = args.method or ["csp", "cpsat"]
    scenarios = [s for s in SCENARIOS if not args.ids or s["id"] in args.ids]
    kwargs: dict = {}
    if set(methods) & {"llm_only", "agent"}:
        from agent.config import load_config, make_client

        cfg = load_config()
        choice = cfg.model(args.model)
        kwargs = {"client": make_client(choice), "model": choice.model,
                  "max_steps": cfg.max_steps}
    dataset = load_dataset()
    if args.import_llm_only:
        from scripts.llm_only_run import load as load_llm_only

        RUNS_DIR.mkdir(parents=True, exist_ok=True)
        with (RUNS_DIR / "llm_only.jsonl").open("a", encoding="utf-8") as f:
            for rec in import_llm_only(load_llm_only(), dataset):
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    for m in methods:
        extra = kwargs if m in ("llm_only", "agent") else {}
        run(m, scenarios, dataset=dataset, **extra)
    print(write_outputs(load_runs()))


if __name__ == "__main__":
    main()
