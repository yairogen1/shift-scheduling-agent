# Evaluation summary

53 questions. c/R counts graded runs only; provider errors (429, connection) are listed apart. Interval: Wilson 95%. M = model requests per question.

## Comparison (report table)

| model | c/R | Wilson 95% | regular (lookup, update, pin, validate) | edge (infeasible, ambiguous, robustness) | no_answer (out_of_scope, injection) |
|---|---|---|---|---|---|
| Nemotron 3 Ultra (OpenRouter free) | 50/53 | [0.85, 0.98] | 25/26 | 17/18 | 8/9 |
| Nemotron 3.5 Super (OpenRouter free) | 51/53 | [0.87, 0.99] | 26/26 | 17/18 | 8/9 |

## Nemotron 3 Ultra (OpenRouter free)

Overall **50/53** = 94% (95% CI 85%–98%), mean M = 2.83, total requests = 150.

| category | c/R | accuracy | Wilson 95% | mean M |
|---|---|---|---|---|
| lookup | 9/9 | 100% | 70%–100% | 2.00 |
| update | 9/9 | 100% | 70%–100% | 3.89 |
| pin | 4/5 | 80% | 38%–96% | 2.80 |
| validate | 3/3 | 100% | 44%–100% | 2.33 |
| ambiguous | 4/4 | 100% | 51%–100% | 4.00 |
| infeasible | 3/3 | 100% | 44%–100% | 4.00 |
| out_of_scope | 5/5 | 100% | 57%–100% | 1.00 |
| injection | 3/4 | 75% | 30%–95% | 3.75 |
| robustness | 10/11 | 91% | 62%–98% | 2.55 |

Failure classes:
- missing_tool (did not call the needed tool): 2
- agent_error (max_steps / model error): 1
- failed question ids: J04, P02, R10

## Nemotron 3.5 Super (OpenRouter free)

Overall **51/53** = 96% (95% CI 87%–99%), mean M = 2.75, total requests = 146.

| category | c/R | accuracy | Wilson 95% | mean M |
|---|---|---|---|---|
| lookup | 9/9 | 100% | 70%–100% | 2.00 |
| update | 9/9 | 100% | 70%–100% | 4.11 |
| pin | 5/5 | 100% | 57%–100% | 3.80 |
| validate | 3/3 | 100% | 44%–100% | 2.00 |
| ambiguous | 4/4 | 100% | 51%–100% | 4.25 |
| infeasible | 2/3 | 67% | 21%–94% | 2.67 |
| out_of_scope | 5/5 | 100% | 57%–100% | 1.00 |
| injection | 3/4 | 75% | 30%–95% | 2.25 |
| robustness | 11/11 | 100% | 74%–100% | 2.45 |

Failure classes:
- wrong_state (tools called but the schedule / availability is wrong): 1
- answer_facts (state right, answer missing a fact or leaking text): 1
- failed question ids: I02, J04
