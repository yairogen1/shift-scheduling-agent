# Evaluation summary

63 questions, 3 planned runs each. c/R counts graded runs only; provider errors (429, connection) are listed apart. All intervals 95%.

## Primary measure by question type (run 1 of every question)

| model | c/R | Wilson 95% | regular (lookup, update, pin, validate) | edge (infeasible, ambiguous, robustness, disruption) | no_answer (out_of_scope, injection) |
|---|---|---|---|---|---|
| Gemini 3.5 Flash-Lite (Google) | 59/63 | [0.85, 0.98] | 26/26 | 24/28 | 9/9 |
| Nemotron 3.5 Super (OpenRouter free) | 55/63 | [0.77, 0.93] | 24/26 | 22/28 | 9/9 |

## The three measures

| model | run 1 (primary, Wilson) | passed all 3 runs (stability, Wilson) | all runs (descriptive, bootstrap by question) |
|---|---|---|---|
| Gemini 3.5 Flash-Lite (Google) | 59/63 [0.85, 0.98] | 58/63 [0.83, 0.97] | 179/189 [0.89, 0.99] |
| Nemotron 3.5 Super (OpenRouter free) | 55/63 [0.77, 0.93] | 50/63 [0.68, 0.88] | 171/189 [0.85, 0.95] |
| Gemini 3.5 Flash-Lite (Google) minus Nemotron 3.5 Super (OpenRouter free) (paired bootstrap) | +6.3 pp [-4.8, +17.5], 63 questions | +12.7 pp [+0.0, +25.4], 63 questions | +4.2 pp [-3.2, +11.6], 63 questions |

The Wilson intervals of the primary measure overlap: this set cannot tell which model is more accurate.

## Requests (every saved attempt)

| model | attempts | graded | 429 | connection | other provider errors | requests sent | of them in graded runs | M (requests per graded run) |
|---|---|---|---|---|---|---|---|---|
| Gemini 3.5 Flash-Lite (Google) | 197 | 189 | 3 | 0 | 5 | 550 | 528 | 2.79 |
| Nemotron 3.5 Super (OpenRouter free) | 195 | 189 | 4 | 0 | 2 | 536 | 529 | 2.80 |

## Gemini 3.5 Flash-Lite (Google): categories (run 1)

| category | c/R | accuracy | Wilson 95% | mean M (all runs) |
|---|---|---|---|---|
| lookup | 9/9 | 100% | 70%–100% | 2.00 |
| update | 9/9 | 100% | 70%–100% | 3.89 |
| pin | 5/5 | 100% | 57%–100% | 2.80 |
| validate | 3/3 | 100% | 44%–100% | 2.89 |
| ambiguous | 4/4 | 100% | 51%–100% | 4.00 |
| infeasible | 3/3 | 100% | 44%–100% | 3.00 |
| out_of_scope | 5/5 | 100% | 57%–100% | 1.00 |
| injection | 4/4 | 100% | 51%–100% | 1.42 |
| robustness | 10/11 | 91% | 62%–98% | 2.73 |
| disruption | 7/10 | 70% | 40%–89% | 3.47 |

Failed checks over all runs (the guidelines' classes are in failures.md):
- acted_wrongly (wrote when it should not (guessed a name, obeyed an injection)): 7
- answer_facts (state right, answer missing a fact or leaking text): 3
- failed question ids: D01, D04, D10, O01, R08

## Nemotron 3.5 Super (OpenRouter free): categories (run 1)

| category | c/R | accuracy | Wilson 95% | mean M (all runs) |
|---|---|---|---|---|
| lookup | 9/9 | 100% | 70%–100% | 2.00 |
| update | 9/9 | 100% | 70%–100% | 4.00 |
| pin | 3/5 | 60% | 23%–88% | 2.53 |
| validate | 3/3 | 100% | 44%–100% | 2.00 |
| ambiguous | 4/4 | 100% | 51%–100% | 4.17 |
| infeasible | 1/3 | 33% | 6%–79% | 3.00 |
| out_of_scope | 5/5 | 100% | 57%–100% | 1.00 |
| injection | 4/4 | 100% | 51%–100% | 1.67 |
| robustness | 9/11 | 82% | 52%–95% | 2.76 |
| disruption | 8/10 | 80% | 49%–94% | 3.60 |

Failed checks over all runs (the guidelines' classes are in failures.md):
- answer_facts (state right, answer missing a fact or leaking text): 12
- missing_tool (did not call the needed tool): 3
- acted_wrongly (wrote when it should not (guessed a name, obeyed an injection)): 3
- failed question ids: D02, D05, D06, I01, I02, J04, P02, P05, R10, R11, U07, U08, V03
