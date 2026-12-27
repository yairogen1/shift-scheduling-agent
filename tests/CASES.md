# Test case table (written from the spec, not from the code)

Source of every expected result: `README.md` ("Scheduling rules"), the hard rules in `CLAUDE.md`
("tools return `{"error": ...}` and never raise") and the tool schemas in `tools/registry.py`.
Method from session 8: at least one case per category for every tool; the expected value is
decided by a person from the spec (the oracle), and only then turned into pytest code.
Tests: `tests/test_rules.py` (rules and categories) and `tests/test_tools.py` (scenarios).

Categories: **N** normal · **B** boundary · **E** empty or missing · **I** invalid · **R** business rule.

## `check_schedule` / `validate_schedule` (the single source of truth for "valid")

| # | Cat | Input | Expected (from the spec) |
|---|---|---|---|
| V1 | N | the baseline schedule of week 2027-01-03 | valid, 0 violations |
| V2 | R1 | slot 2027-01-03 morning needs 3 pickers; schedule has exactly 3 | no `coverage` violation for that slot |
| V3 | B/R1 | the same slot with 2 pickers | `coverage` violation, "needs 3, has 2" |
| V4 | R1 | E02 (picker only) assigned as forklift | `skill` violation |
| V5 | B/R2 | E01 (max 5) in 5 shifts on 5 different days | no `max_shifts_per_week` violation |
| V6 | B/R2 | E01 in 6 shifts | `max_shifts_per_week` violation, "6 shifts, max 5" |
| V7 | R2 | E01 in two shifts on the same day | `one_shift_per_day` violation |
| V8 | B/R3 | E01 night on 01-04, evening on 01-05 | no `rest_after_night` violation |
| V9 | R3 | E01 night on 01-04, morning on 01-05 | `rest_after_night` on 01-05 |
| V10 | B/R3 | E01 night on Saturday 01-09 (published in the previous week), morning on Sunday 01-10 | `rest_after_night` on 01-10. Was a bug: the check stopped at the end of the week |
| V18 | B/R3 | the same conflict, validating the week that holds the night (the morning is published in the next week) | `rest_after_night` on 01-10 |
| V19 | B/R3 | night on Saturday of the previous week, evening on Sunday | no `rest_after_night` |
| V11 | R4 | E01 marked unavailable, then scheduled | `availability` violation |
| V12 | I | employee `E99` | `unknown_employee` violation |
| V13 | I | date outside the week | `bad_slot` violation |
| V14 | E | explicit empty schedule `[]` | `{"error": ...}` "no schedule ... yet" |
| V15 | E | assignment without `date` | `{"error": ...}` "malformed assignment" |
| V16 | I | unknown week | `{"error": ...}` "no data for week" |
| V17 | R | baseline without Sunday, through `validate_schedule` | `valid: false`, only `coverage` violations. Added after mutant m12 survived |

## `update_availability`

| # | Cat | Input | Expected |
|---|---|---|---|
| U1 | N | E01, 2027-01-05, unavailable, all day | `updated`, three shifts, E01 not available in any of them |
| U2 | N | E01, one shift only | only that shift changes |
| U3 | R | "יוסי" (two employees) | `ambiguous_name` with E02 and E03, nothing changes |
| U4 | I | shift "noon" | error "unknown shift" |
| U5 | B | the day after the last planned week (2027-01-17) | error "outside the planning horizon" |
| U6 | E | `employee=None` | `{"error": ...}`, no exception. **Was a bug: AttributeError** |
| U7 | E | `employee=""` | `{"error": ...}` |
| U8 | E | `date=None` | `{"error": ...}`, no exception. **Was a bug: TypeError** |
| U9 | E | `available=None` | `{"error": ...}` and nothing changes. **Was a bug: silently marked unavailable** |
| U10 | R | "דנה כהנ", "נטע קלין" (final letter, doubled yod) | the right employee, with `name_note` |
| U11 | R | "דני כהן", "דינה כהן", "הילה וקנן" (only similar) | `unknown_name` with `did_you_mean`, nothing changes; the same in a pin. **Was a bug: applied to the closest employee** |

## `get_week`

| # | Cat | Input | Expected |
|---|---|---|---|
| G1 | N | week 2027-01-03, employee E01 | E01's slots only |
| G2 | I | shift "noon" | error "unknown shift" |
| G3 | I | date outside the week | error "is not in the week" |
| G4 | E | `week_start=None` | error "no data for week" |
| G5 | R | the stored schedule breaks a rule (RT09, RT19), every filter | availability, nobody assigned, no totals, `no_legal_schedule`. **Was a bug: returned as the schedule** |
| G6 | B | only past violations | the normal output |

## `solve_schedule`

| # | Cat | Input | Expected |
|---|---|---|---|
| S1 | N | both weeks from the baseline | `ok`, passes `check_schedule` |
| S2 | E | `pins=[]` | the same result as no pins |
| S3 | R | Dana (the Friday forklift driver) unavailable on Friday | `infeasible`, the uncovered slot is Friday forklift, the current schedule is kept |
| S4 | R3 | pin E01 night 01-04 + morning 01-05 | `infeasible`, `pin_conflicts` |
| S8 | R3 | E01 worked Saturday night (previous week); pin E01 Sunday morning in the next week | `infeasible` |
| S9 | R3 | E01 works Sunday morning (next week); pin E01 Saturday night | `infeasible` |
| S10 | R3 | everyone available on Sunday morning; solve week 1, then week 2 | both `ok` and both valid |
| S5 | I | pin with employee E99 | error "unknown employee_id in pins" |
| S6 | I | pin to a slot where the employee is unavailable | `infeasible`, reason "not available" |
| S7 | I | unknown week | error "no data for week" |

## `call_tool` (registry)

| # | Cat | Input | Expected |
|---|---|---|---|
| T1 | N | 4 schemas | exactly 4 tools |
| T2 | I | unknown tool name | error "unknown tool" |
| T3 | I | arguments that are not JSON | error "not valid JSON" |
| T4 | E | a required argument is missing | error "bad arguments" |

## Mid-week changes: `solve_schedule(..., freeze_before)` / `state.today`

Spec: README "Mid-week changes". Days before today already happened and are kept as they are.

| # | Cat | Input | Expected |
|---|---|---|---|
| F1 | N | Wednesday's morning forklift driver sick on Wednesday, freeze from Wednesday | `ok`, `frozen_days` = Sun–Tue, Sun–Tue unchanged |
| F2 | R | the same | no added or removed assignment is dated before Wednesday |
| F3 | B | freeze on the first day of the week | `frozen_days` = [], the same optimum as no freeze (same number of changes and night spread; CP-SAT may return either of two tied optima, so the assignments themselves are not compared) |
| F4 | B | freeze on Saturday | only Saturday can change |
| F5 | B | freeze after the last day of the week | error "nothing left to plan" |
| F6 | I | freeze date "Wednesday" | error naming `freeze_before` |
| F7 | I | pin on a frozen day | error "frozen" |
| F8 | R2 | E01 (max 5) worked Sun–Thu (frozen); pin E01 on Friday | `infeasible`: frozen shifts count toward the maximum |
| F9 | R3 | E01 worked Tuesday night (frozen); pin E01 Wednesday morning | `infeasible`: the rest rule crosses the freeze line |
| F10 | E | no `freeze_before`, `state.today` = Wednesday | same as freeze from Wednesday |
| F11 | R | someone reported unavailable for Monday after working it, freeze from Wednesday | `ok`, Monday's assignment kept (history), no violation on open days |

Freeze by shift (the lecturer's case: the schedule was approved, and moments before a shift a
worker calls off). `state.now_shift` is the next shift to start today; shifts of today before it
already started and are kept exactly like past days. Shift order: morning < evening < night.
`now_shift` = morning (or none) is the day freeze above. Not exposed to the model.

| # | Cat | Input | Expected |
|---|---|---|---|
| F12 | N | today Wednesday, `now_shift` = evening; a worker of Wednesday evening calls off | `ok`; Sun–Tue and Wednesday morning unchanged; `frozen_shifts` = [Wednesday morning]; the worker is off Wednesday evening |
| F13 | R | the same | no added or removed assignment is before the cut (a past day or Wednesday morning) |
| F14 | R2 | E01 worked Wednesday morning (frozen); pin E01 Wednesday evening | `infeasible`: one shift per day holds across the cut |
| F15 | R2 | E01 (max 5) worked Sun–Wed morning (4, frozen, `now_shift` = evening); pin E01 on Thursday and Friday | `infeasible` (4 + 2 > 5): today's frozen morning counts toward the maximum; the same pins with `now_shift` = morning are not blocked by the maximum (3 frozen + 2) |
| F16 | R3 | `now_shift` = night; E01 pinned Wednesday night, Thursday morning (open) | `infeasible`: the rest rule still applies after the cut |
| F17 | B | `now_shift` = morning | the same optimum as the day freeze from Wednesday (`frozen_shifts` = []) |
| F18 | B | `now_shift` = night | Wednesday morning and evening unchanged; only night onward may change |
| F19 | I | `now_shift` = "noon" | error naming `now_shift` |
| F20 | I | pin on Wednesday morning when `now_shift` = evening | error "frozen" |
| F21 | R | the worker of Wednesday morning reports after the fact that they could not come, `now_shift` = evening | `ok`, the morning assignment kept (history), no violation from the cut on |
| F22 | E | `now_shift` set, `today` not set | no freeze at all (a shift without a day means nothing) |
| F23 | R | `is_past` (shared by the solver, `sim/run_week.py` and the grader) | a violation before the cut is past; Wednesday morning is past only when `now_shift` is evening or night; a rest violation dated Wednesday is a morning; a violation without a date is never past |
| F24 | R | Wednesday night's forklift operator (E03) calls off before the night (`now_shift` = night) | `infeasible`: forklift missing Wednesday night, Dana (E01) "already works another shift that day". With the day freeze (`now_shift` = morning) the same call-off returned `ok` only by moving a shift that had already happened |
| F25 | N | `build_system_prompt` with `now_shift` = evening; with none or morning | evening: says it is just before the evening shift and this morning is kept (`frozen_shifts`); none or morning: the same text as before (prompt unchanged for every existing question) |
| F26 | N/E | `config.toml` `[app] now_shift`; a config without it | read into `AppConfig.now_shift`; missing → None |
| F27 | R | `sim/run_week.py` `past_changed` / `changed_count` and the grader's `past_unchanged` with `now_shift` = evening | a change on Wednesday morning is past (counted in `past_changed`, fails `past_unchanged`); a change on Wednesday evening is not |

## An approved schedule is the starting point: `SchedulingState.resume(runtime_dir)`

Spec: "אשר סידור" saves `schedule_<week>_<stamp>.json` under `data/runtime/`; a new session must
start from the latest approved schedule of each week, with the availability it was approved
with. `fresh()` stays the published baseline (eval and simulation are reproducible). Tests use a
temp dir, never the real `data/runtime/`.

| # | Cat | Input | Expected |
|---|---|---|---|
| A1 | E | no runtime dir; an empty one | the same schedules and overrides as `fresh()`; nothing loaded |
| A2 | N | a week re-solved after a call-off, approved, then `resume` | that week's schedule and its overrides as approved; `loaded` names the file |
| A3 | R | two approvals of the same week | the latest wins |
| A4 | R | an approval of week 1 only | week 2 is as published (no schedule yet); only week 1 is loaded |
| A5 | R | the week-1 file also holds an override dated in week 2 | only overrides inside the approved week are restored |
| A6 | I | a file that is not JSON; a file of an unknown week | skipped and listed in `skipped`, never raises; the other files still load |
| A7 | N | resume, change, approve again, resume | the second approval keeps the first one's overrides (the chain holds) |
| A8 | B | two approvals in the same second | two files, not one overwritten |

## Classic CSP baseline: `baselines.csp_backtracking.solve_csp`

Spec: the same four README rules; the result must pass `check_schedule`. It optimises nothing.

| # | Cat | Input | Expected |
|---|---|---|---|
| K1 | N | both weeks, all heuristics | `ok`, 94 assignments (sum of required counts), `check_schedule` = [] |
| K2 | N | each mix of MRV / forward checking / LCV, 5 s limit | `ok` and valid, or `timeout`; never an invalid schedule |
| K3 | R | Dana unavailable on Friday | `infeasible`, no assignments |
| K4 | B | time limit 0 | `timeout`, no assignments |
| K5 | R4 | a scheduled worker becomes unavailable | `ok`, that worker is not on that day |
| K6 | N | counters (as in the lesson simulator) | variables = 94, steps ≥ variables, backtracks ≥ 0, dead_ends ≥ 0 |
| K7 | I | unknown week | error "no data for week" |
| K8 | R | any call | the session schedule (`state.current`) is unchanged |
| K9 | R3 | Saturday-night workers of week 1 made available on Sunday morning of week 2 | none of them works that Sunday morning |
| K10 | N | AC-3 + MRV + LCV, both weeks | `ok` and valid |
| K11 | R | AC-3, Dana unavailable on Friday | `infeasible` |
| K12 | N | AC-3 alone, static order, 5 s | `ok` and valid, or `timeout` |
| K13 | R | a full solution S; assign the first 1/10/40/80 variables as in S | every value of S survives both filters (soundness); AC-3 domains ⊆ forward-checking domains, strictly smaller somewhere (theory of lesson 4) |
| K14 | N | ablation table, 2 configs, 1 s | one row per config with the counters; the all-on config is `ok`; the markdown names every config |

## Stochastic events: `sim/events.py`

Spec: module docstring (daily rates absence 0.20, sick 0.05, return 0.05; half of the absences
target a scheduled forklift operator; events only touch availability; same seed, same events).

| # | Cat | Input | Expected |
|---|---|---|---|
| E1 | N | the same seed twice | identical events |
| E2 | N | 20 different seeds | more than 10 different weeks |
| E3 | R | every absence over 200 seeds | the worker was scheduled in that slot |
| E4 | R | forklift share of absences over 200 seeds | between 0.5 and 0.72 (spec: 0.5 + 0.5 × 3/14 ≈ 0.61) |
| E5 | B | all rates 0 | no events |
| E6 | B | absence rate 1, others 0 | exactly one absence on each of the 7 days |
| E7 | N | apply an absence | only that slot becomes unavailable |
| E8 | N | apply sick from Thursday | unavailable in every shift from Thursday to Saturday, earlier days untouched |
| E9 | N | apply a return | available in that slot |
| E10 | N | every event over 30 seeds | all three types occur; the Hebrew message has the name and the date |
| E11 | R | events of a week | inside the week, in date order |
| E12 | I | rate 1.5 / a day outside the week / unknown event type | `ValueError` |

## Classic CSP, mid-week repair: `solve_csp(..., freeze_before=...)`

Spec: like `solve_schedule`, days before the freeze date are kept and still count toward the
weekly maximum and the rest rule; the rest of the week is searched again.

| # | Cat | Input | Expected |
|---|---|---|---|
| K15 | N | a Wednesday worker sick Wed-Sat, freeze Wednesday | `ok`; Sun-Tue identical; the worker is not on from Wednesday; the whole week passes `check_schedule`; fewer than 94 variables |
| K16 | R3 | Tuesday-night workers made available on Wednesday morning, freeze Wednesday | none of them works Wednesday morning |
| K17 | B/I | `state.today` set; freeze after the week; freeze "Wednesday" | today is the default; error "nothing left to plan"; error "ISO date" |

## Week simulation and Monte Carlo: `sim/run_week.py`, `scripts/monte_carlo.py`

Spec: module docstring of `sim/run_week.py` (day by day, today frozen behind; ground truth from
CP-SAT on a copy; handled = valid schedule when one exists, "infeasible" reported when none does).

| # | Cat | Input | Expected |
|---|---|---|---|
| W1 | N | the same seed twice, CP-SAT | the same events and records |
| W2 | N | 6 weeks, CP-SAT | every event handled; each repair changes exactly the minimum |
| W3 | R | one absence every day, 4 weeks, CP-SAT and backtracking | at least 20 events; no assignment before today ever changes |
| W4 | N | the same with backtracking | every repair is valid; never fewer changes than CP-SAT, more in total |
| W5 | R | Dana sick from Friday (no valid schedule), CP-SAT and backtracking | `reported_infeasible`; the forklift gap is listed; the week goes on from a valid schedule without Dana |
| W6 | R | any event | the given state is not modified |
| W7 | N | fake agent: update_availability, solve_schedule, answer | `repaired`, 3 requests, the Hebrew message is the user turn; the tool arguments and statuses are kept |
| W8 | R | fake agent that only answers in text | `failed` (schedule invalid); the week goes on from a valid schedule |
| W9 | R | fake agent on Dana sick from Friday that gets "infeasible" | `reported_infeasible` |
| W10 | B | the model returns 429 | `provider_error`, the week stops; left out of the summary |
| W11 | N | no events; 3 weeks with an absence every day | empty week is a success; summary counts and Wilson interval; the markdown row |
| W12 | I | unknown method / week; agent without a client | `ValueError` |
| W13 | N | the script run twice on overlapping seeds | seeds already done are skipped; the table is written; a seed run again after a 429 keeps only the latest record |

## LLM only, no tools: `baselines/llm_only.py`, `scripts/llm_only_run.py`

Spec: module docstring (the model gets the data as text and returns the week as JSON; judged by
`check_schedule`; one call = one request; never modifies the state).

| # | Cat | Input | Expected |
|---|---|---|---|
| L1 | N | prompt for week 1 | every employee, every requirement row, the rules, the unavailable slots; current schedule only when asked; the manager's note |
| L2 | R | prompt mid-week (today Wednesday) | current schedule and "days before ... already happened" |
| L3 | N | rows as lists / objects / in a code fence after `<think>` / inside other text | parsed to the same assignments |
| L4 | I | empty, no JSON, `assignments` not a list, a row of 2 fields, a bare list | `None` |
| L5 | N | the model returns the published (valid) schedule | `ok`, 0 violations, coverage 100%, one request, no tools offered |
| L6 | R1/R4 | a dropped row, an unavailable worker, an unknown employee | `invalid`; coverage, unknown_employee and availability/skill counted; coverage below 100% |
| L7 | I | an answer without JSON | `parse_error`, raw text kept |
| L8 | B | 429 | `provider_error`, `rate_limit` |
| L9 | R | mid-week answer that drops a Sunday row | `past_changed` 1, `invalid` |
| L10 | R/I | any call; unknown week | state unchanged; error "no data for week" |
| L11 | N | records: valid, no JSON, 429 | one table row, R = 2 (429 left out), valid 1/2 |
| L12 | N/B | the valid schedule streamed in pieces; the same with a time cap already passed | `ok` (request sent with `stream`); `timeout`, nothing judged |

## Disruption questions in the eval set: `eval/questions.jsonl` (D01-D10), `eval/grading.py`

Spec: a question may set `today`; the conversation happens that day. `past_unchanged`: days
before today equal the published schedule. `valid_from_today`: no violation from today on.
The expected outcome of each question was checked against CP-SAT (D02 and D06 have no valid
schedule: a forklift operator is missing on Friday; D10 has none either: the night forklift
operator calls off and every other one is unavailable or already worked that day).

| # | Cat | Input | Expected |
|---|---|---|---|
| DQ1 | N | the question set | 6-10 `disruption` questions, all after Sunday, at least one with no valid schedule; every oracle passes (`test_oracle_passes`) |
| DQ2 | R | D02 (sick Wednesday to Saturday) with only Wednesday marked | wrong: `override:E03/2027-01-07/...` fails (the seed-9 failure of the Monte Carlo) |
| DQ3 | R | D01 with the availability update but no re-solve | wrong: `called:solve_schedule` and `valid_from_today` fail |
| DQ4 | R | D01 after a Monday assignment was changed | wrong: `past_unchanged` fails |
| DQ5 | B | someone reported sick for Monday after the fact | `valid_from_today` passes, `valid_week` does not |
| DQ6 | N | the runner on D01 with a fake model | the system prompt says "Today is 2027-01-06"; graded correct |
| DQ7 | N | the report | `disruption` is in the edge-case group; `past_unchanged` is a wrong-state failure |
| DQ8 | R | D09 (forklift operator calls off just before Wednesday evening, `now_shift` = evening) replayed without the shift cut | wrong: only `past_unchanged` fails (the day freeze moves Dana from this morning to the evening); with the cut the oracle passes |
| DQ9 | N | the runner on D10 (`now_shift` = night) | the system prompt says "just before the night shift"; the state has today and now_shift |

## The comparison: `eval/csp_comparison.py` (task B4)

Spec: module docstring (four methods, six scenarios, `check_schedule` from today on, ground truth
from CP-SAT; correct = valid schedule when one exists, "infeasible" reported when none does).

| # | Cat | Input | Expected |
|---|---|---|---|
| C1 | N | the six scenarios | S1-S5 have a valid schedule, S6 does not (a forklift operator missing on Friday) |
| C2 | N | CSP and CP-SAT on every scenario | all correct; the past never changes; full coverage, 0 violations where feasible |
| C3 | R | S3-S5, both solvers; S6 | CP-SAT changes at least one assignment and never more than the CSP; only CP-SAT explains the gap |
| C4 | R4 | LLM only answers with the published week in S3 (the absent worker still on) | wrong, one availability violation, one streamed request, the manager's message in the prompt |
| C5 | R | LLM only on S6 | wrong: it writes a schedule and never says none exists |
| C6 | N | fake agent repairs S3; fake agent on S6 gets "infeasible" and names a forklift operator | correct (S3 changes ≥ 1, past kept, prompt says today is Wednesday); correct and explains (S6) |
| C7 | R | fake agent that only answers in text | wrong, `no_solve`, the availability violation is counted |
| C8 | N | an LLM-only record from task B3 for week 1 only | imported as S1, nothing for S2 |
| C9 | N | the runner twice on overlapping scenarios; a wrong agent result | done scenarios skipped; summary rows; one tooltip per marker and legend entry; the wrong result is hollow |
| C10 | I | unknown method; a model method without a client | `ValueError` |
