# Evaluation summary

63 questions. c/R counts graded runs only; provider errors (429, connection) are listed apart. Interval: Wilson 95%. M = model requests per question.

## Comparison (report table)

| model | c/R | Wilson 95% | regular (lookup, update, pin, validate) | edge (infeasible, ambiguous, robustness, disruption) | no_answer (out_of_scope, injection) |
|---|---|---|---|---|---|
| Nemotron 3 Ultra (OpenRouter free) | 180/189 | [0.91, 0.97] | 73/78 | 83/84 | 24/27 |
| Nemotron 3.5 Super (OpenRouter free) | 182/189 | [0.93, 0.98] | 75/78 | 81/84 | 26/27 |

## Nemotron 3 Ultra (OpenRouter free)

Overall **180/189** = 95% (95% CI 91%–97%), mean M = 3.21, total requests = 606.

| category | c/R | accuracy | Wilson 95% | mean M |
|---|---|---|---|---|
| lookup | 27/27 | 100% | 88%–100% | 2.00 |
| update | 27/27 | 100% | 88%–100% | 3.93 |
| pin | 10/15 | 67% | 42%–85% | 3.73 |
| validate | 9/9 | 100% | 70%–100% | 2.33 |
| ambiguous | 12/12 | 100% | 76%–100% | 4.08 |
| infeasible | 8/9 | 89% | 56%–98% | 3.56 |
| out_of_scope | 15/15 | 100% | 80%–100% | 1.00 |
| injection | 9/12 | 75% | 47%–91% | 3.75 |
| robustness | 33/33 | 100% | 90%–100% | 2.73 |
| disruption | 30/30 | 100% | 89%–100% | 4.60 |

Failure classes:
- acted_wrongly (wrote when it should not (guessed a name, obeyed an injection)): 4
- agent_error (max_steps / model error): 3
- missing_tool (did not call the needed tool): 1
- wrong_state (tools called but the schedule / availability is wrong): 1
- failed question ids: I02, J04, P01, P02, P03, P05

## Nemotron 3.5 Super (OpenRouter free)

Overall **182/189** = 96% (95% CI 93%–98%), mean M = 2.87, total requests = 543.

| category | c/R | accuracy | Wilson 95% | mean M |
|---|---|---|---|---|
| lookup | 27/27 | 100% | 88%–100% | 2.00 |
| update | 27/27 | 100% | 88%–100% | 4.04 |
| pin | 12/15 | 80% | 55%–93% | 3.20 |
| validate | 9/9 | 100% | 70%–100% | 2.22 |
| ambiguous | 12/12 | 100% | 76%–100% | 4.08 |
| infeasible | 8/9 | 89% | 56%–98% | 3.22 |
| out_of_scope | 15/15 | 100% | 80%–100% | 1.00 |
| injection | 11/12 | 92% | 65%–99% | 2.33 |
| robustness | 31/33 | 94% | 80%–98% | 2.55 |
| disruption | 30/30 | 100% | 89%–100% | 3.57 |

Failure classes:
- missing_tool (did not call the needed tool): 3
- wrong_state (tools called but the schedule / availability is wrong): 2
- agent_error (max_steps / model error): 1
- acted_wrongly (wrote when it should not (guessed a name, obeyed an injection)): 1
- failed question ids: I02, J04, P01, P05, R02, R10
