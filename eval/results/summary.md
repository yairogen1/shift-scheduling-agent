# Evaluation summary

61 questions. c/R counts graded runs only; provider errors (429, connection) are listed apart. Interval: Wilson 95%. M = model requests per question.

## Comparison (report table)

| model | c/R | Wilson 95% | regular (lookup, update, pin, validate) | edge (infeasible, ambiguous, robustness, disruption) | no_answer (out_of_scope, injection) |
|---|---|---|---|---|---|
| Nemotron 3 Ultra (OpenRouter free) | 151/159 | [0.90, 0.97] | 75/78 | 52/54 | 24/27 |
| Nemotron 3.5 Super (OpenRouter free) | 178/183 | [0.94, 0.99] | 78/78 | 76/78 | 24/27 |

## Nemotron 3 Ultra (OpenRouter free)

Overall **151/159** = 95% (95% CI 90%–97%), mean M = 2.84, total requests = 452.

| category | c/R | accuracy | Wilson 95% | mean M |
|---|---|---|---|---|
| lookup | 27/27 | 100% | 88%–100% | 2.00 |
| update | 27/27 | 100% | 88%–100% | 3.89 |
| pin | 12/15 | 80% | 55%–93% | 3.00 |
| validate | 9/9 | 100% | 70%–100% | 2.22 |
| ambiguous | 12/12 | 100% | 76%–100% | 4.08 |
| infeasible | 9/9 | 100% | 70%–100% | 3.78 |
| out_of_scope | 15/15 | 100% | 80%–100% | 1.00 |
| injection | 9/12 | 75% | 47%–91% | 3.50 |
| robustness | 31/33 | 94% | 80%–98% | 2.67 |
| disruption | 0/0 | – | – | – |

Failure classes:
- agent_error (max_steps / model error): 4
- missing_tool (did not call the needed tool): 2
- acted_wrongly (wrote when it should not (guessed a name, obeyed an injection)): 2
- failed question ids: J04, P01, P02, R10, R11

## Nemotron 3.5 Super (OpenRouter free)

Overall **178/183** = 97% (95% CI 94%–99%), mean M = 2.89, total requests = 529.

| category | c/R | accuracy | Wilson 95% | mean M |
|---|---|---|---|---|
| lookup | 27/27 | 100% | 88%–100% | 2.00 |
| update | 27/27 | 100% | 88%–100% | 4.04 |
| pin | 15/15 | 100% | 80%–100% | 3.53 |
| validate | 9/9 | 100% | 70%–100% | 2.00 |
| ambiguous | 12/12 | 100% | 76%–100% | 4.25 |
| infeasible | 7/9 | 78% | 45%–94% | 3.11 |
| out_of_scope | 15/15 | 100% | 80%–100% | 1.00 |
| injection | 9/12 | 75% | 47%–91% | 2.92 |
| robustness | 33/33 | 100% | 90%–100% | 2.45 |
| disruption | 24/24 | 100% | 86%–100% | 3.54 |

Failure classes:
- wrong_state (tools called but the schedule / availability is wrong): 2
- answer_facts (state right, answer missing a fact or leaking text): 2
- agent_error (max_steps / model error): 1
- failed question ids: I02, J04
