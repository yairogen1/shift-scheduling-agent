"""Mutation testing for tools/validate.py, the single source of truth for "valid" (session 8).

Each mutant is a small, plausible bug written by hand (old text -> new text). For every mutant
the whole test suite runs in a fresh process with MUTANT=<id>; tests/conftest.py applies the
mutant before anything imports the validator. Killed = at least one test failed. Survived = all
tests passed, so a test is missing. Score = killed / mutants, with a 95% Wilson interval.

    .venv/bin/python -m scripts.mutation_check          # -> eval/results/mutation.md
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / "tools" / "validate.py"
OUT = ROOT / "eval" / "results" / "mutation.md"

# (id, what the bug is, old text, new text). Every old text occurs exactly once in TARGET.
MUTANTS: list[tuple[str, str, str, str]] = [
    ("m1", "coverage: exact count reported as missing (< becomes <=)",
     "if got < r.count:", "if got <= r.count:"),
    ("m2", "coverage: one worker short is accepted",
     "if got < r.count:", "if got < r.count - 1:"),
    ("m3", "skill check removed",
     'if a["skill"] not in emp["skills"]:', "if False:"),
    ("m4", "availability check removed",
     'if not state.is_available(a["employee_id"], a["date"], a["shift"]):', "if False:"),
    ("m5", "two shifts on one day accepted",
     "if len(shifts) > 1:", "if len(shifts) > 2:"),
    ("m6", "weekly maximum itself reported as a violation (> becomes >=)",
     'if emp and n > emp["max_shifts_per_week"]:', 'if emp and n >= emp["max_shifts_per_week"]:'),
    ("m7", "one shift over the weekly maximum accepted",
     'if emp and n > emp["max_shifts_per_week"]:',
     'if emp and n > emp["max_shifts_per_week"] + 1:'),
    ("m8", "rest rule checks the next evening instead of the next morning",
     '"morning" in per_emp_day.get(', '"evening" in per_emp_day.get('),
    ("m9", "rest rule removed",
     'if "night" in shifts and i + 1', "if False and i + 1"),
    ("m10", "unknown employee silently ignored",
     'violations.append({"rule": "unknown_employee", "employee_id": a["employee_id"]})', "pass"),
    ("m11", "date outside the week not reported",
     'if a["date"] not in day_index or a["shift"] not in SHIFTS:', 'if a["shift"] not in SHIFTS:'),
    ("m12", "validate_schedule always says valid",
     '"valid": not live,', '"valid": True,'),
    ("m13", "rest rule ignores a night in the previous week",
     'if day == days[0] and "morning" in shifts and eid in night_before:', "if False:"),
    ("m14", "rest rule ignores a morning in the next week",
     'if day == days[-1] and "night" in shifts and eid in morning_after:', "if False:"),
    ("m15", "neighbouring days off by one (looks two days away)",
     "before, after = _shift_day(days[0], -1), _shift_day(days[-1], 1)",
     "before, after = _shift_day(days[0], -2), _shift_day(days[-1], 2)"),
    ("m16", "a violation that already happened makes the plan invalid",
     '"valid": not live,', '"valid": not violations,'),
    ("m17", "every violation is filed under the past",
     "live = [v for v in violations if v not in past]", "live = []"),
    ("m18", "today counts as the past",
     "    if day < today:", "    if day <= today:"),
]


def mutated_source(mutant_id: str) -> str:
    """The validator's source with one mutant applied (used by tests/conftest.py)."""
    src = TARGET.read_text(encoding="utf-8")
    _, _, old, new = next(m for m in MUTANTS if m[0] == mutant_id)
    if src.count(old) != 1:
        raise ValueError(f"{mutant_id}: text to mutate occurs {src.count(old)} times, not once")
    return src.replace(old, new)


def run_suite(mutant_id: str | None) -> tuple[int, float]:
    env = {**os.environ, "MUTANT": mutant_id or ""}
    env.pop("EMPTY_IMPL", None)
    t0 = time.perf_counter()
    proc = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider"],
                          cwd=ROOT, env=env, capture_output=True, text=True)
    return proc.returncode, time.perf_counter() - t0


def main() -> None:
    from eval.report import wilson

    code, _ = run_suite(None)
    if code != 0:
        sys.exit("the unmutated suite must pass first")
    rows, killed = [], 0
    for mid, *_ in MUTANTS:
        mutated_source(mid)  # fail fast if the mutant no longer applies
    with ThreadPoolExecutor(max_workers=3) as pool:  # each run is its own process
        results = list(pool.map(run_suite, [m[0] for m in MUTANTS]))
    for (mid, what, _, _), (code, secs) in zip(MUTANTS, results, strict=True):
        # pytest exit codes: 0 all passed, 1 some failed; anything else is an error worth seeing
        status = {0: "survived", 1: "killed"}.get(code, f"error (exit {code})")
        killed += status == "killed"
        rows.append(f"| {mid} | {what} | {status} |")
        print(f"{mid:4} {status:9} {secs:5.1f}s  {what}")
    n = len(MUTANTS)
    lo, hi = wilson(killed, n)
    OUT.write_text(
        "# Mutation score of the test suite on `tools/validate.py`\n\n"
        "Generated by `python -m scripts.mutation_check` (hand-written mutants, session 8).\n\n"
        "| Mutant | Bug | Result |\n|---|---|---|\n" + "\n".join(rows) +
        f"\n\n**Killed {killed}/{n} = {killed / n:.2f}**, 95% Wilson interval "
        f"[{lo:.2f}, {hi:.2f}].\n", encoding="utf-8")
    print(f"killed {killed}/{n}  Wilson 95% [{lo:.2f}, {hi:.2f}]  -> {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
