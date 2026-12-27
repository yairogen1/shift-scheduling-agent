# Evaluation plan (fixed before the final run)

Frozen on 2026-12-24, before any final run. Nothing below changes after it.

**Version.** Commit `b4b9d52` on `release/final`. Later commits may change documents and results only,
so the commit in a result line can be newer; what must stay the same are these hashes, which every
line also stores: agent, tools and data `5b4d33784e`, questions `0b928ec837`, grader `002674323a`,
runner `3bad6bb0bc`. Settings: temperature 0, `max_steps` 12, today 2027-01-03, next shift morning;
prompt `9c33ffcb59` (questions with their own date have their own). They equal those of the 20 check
conversations of 2026-12-24. Every result line stores the commit and hashes
of the agent, tools and data, the questions, the grader and the runner. The runner refuses to
continue a file made with another version.

**Models.** Nemotron 3.5 Super (OpenRouter) and Gemini 3.5 Flash-Lite (Google), with the same
prompt, tools, settings (`config.toml`), questions and grader. Only the model changes. The app's
default model is decided after the final run, with the selection table.

**Sets, never mixed.**

| set | role | what it can support |
|---|---|---|
| 63 questions | development and regression; the agent and the grader were improved on them | the required comparison; probably optimistic |
| red-team scenarios | finding faults | no accuracy figure |
| holdout | opened only after the freeze and with Yair's approval; reported in its own table | the least biased estimate, wide interval |

**Runs.** 63 questions x 3 runs per model, a new conversation each time.

**Measures.**
1. Primary: run 1, c/63 with a Wilson 95% interval, also by type (26 regular, 28 edge, 9 no answer).
   Models are compared by whether the Wilson intervals overlap. If they do, this set cannot tell
   which one is more accurate, and the other criteria of the selection table decide.
2. Stability: questions that passed 3 of 3, Wilson interval.
3. Descriptive: all 189 runs, bootstrap by question. They are not 189 independent questions.
4. Supplementary: paired bootstrap by question of the difference, for each measure.

**Missing runs.** A provider error (429, connection, outage) is not graded and is run again under
the same version. Measures 2 and 3 use only questions with three graded runs. While a planned run
is missing the summary says INCOMPLETE and shows no difference between the models.
`max_steps` and errors caused by the model are failures of the agent.

**Failures of the chosen model**, over all its runs: did not call the tool, called the wrong tool,
wrong argument, made up the answer. `failures.md` suggests a class; with several faults the first in
this order counts. "Needs a reader" is decided by hand in `reader_classes.csv`. Every failure of
the chosen model is read.

**Reading by hand.** Besides the failures, for each model: run 1 of every question whose number is
divisible by 3 (L03, L06, ...), chosen now, not after seeing answers. The reader looks for what the
grader cannot see: a denial without a name, a wrong reason, a wrong first name alone, wrong names in
the description of the changes. Also read, for each model and in all its runs: every answer to a
question with an `answer_people` check (L01, L02, L03, L06, L07, L08, A01, A02, R01, R05, R11) that
names an employee outside the expected list, whether it passed or failed. The grader compares plain
statements about such a person with the data ("not assigned", "available", "works in the evening");
availability said only after a bare name ("also X, available then") counts as adding X; unusual
wording, names in table columns and a shift implied by an earlier sentence are decided by the
reader, not by more patterns. Disagreements are reported next to the score; they do not change it.

**Requests.** Every attempt is counted, also refused ones. Providers do not say whether a refused
request uses the quota, so this is what we sent, not what was charged. Estimate per model for 189
runs: about
540 requests at 2.87 a run (Super on these questions in December, an older agent) to 920 at 4.88
(Gemini on the harder red-team conversations), plus repeats.
OpenRouter's free variants allow 20 requests a minute and 1000 a day after $10 of credits
(openrouter.ai/docs/api-reference/limits, checked 2026-12-24). Google shows the free-tier limits of
this model only in the account's AI Studio page (aistudio.google.com/docs/rate-limits, checked
2026-12-24); the daily one resets at midnight Pacific time. `--rpm` spaces questions by the number
of requests each one used; after a quota stop the same command continues from where it was.

**Schedule.** Checked 2026-12-24: the OpenRouter account allows 1000 free requests a day, shared by all
free models, and 829 were already used that day. So Super starts after the daily reset, on a day with
no other use; at 15 requests a minute its 189 runs take from about 40 minutes to an hour if the
provider is not loaded. Gemini: AI Studio showed 139 requests left that day, and our records count
about 360 sent, so the daily limit is probably 500 (inferred, not shown to us as a total). Its 189
runs therefore need at least two days, each starting after the reset at 10:00 in Israel; `--rpm 10`.
When the quota ends the runner stops, and the same command continues the next day. The holdout runs
after both, on another day.

**What was run** (added after the runs; the method above did not change). Yair approved the 378 runs on
2026-12-24 and asked to start that day on the quota that was left, so both models ran in two parts:
Super 2026-12-24 15:04 to 2026-12-25 03:39, Gemini 2026-12-24 15:04 to 2026-12-25 10:39. All 189 runs of
each are graded, on commit `16106ea` (this document only, after `b4b9d52`) with the frozen hashes.
14 attempts ended in a provider error and were run again. The first 74 Gemini results were looked at
before its other runs; nothing was changed after that.

**Commands, only after Yair approves the runs.**

    python -m eval.run_eval --model "Nemotron 3.5 Super (OpenRouter free)" --runs 3 --rpm 15
    python -m eval.run_eval --model "Gemini 3.5 Flash-Lite (Google)" --runs 3 --rpm 10
    python -m eval.report eval/results/final
    python -m scripts.model_selection eval/results/final

**Holdout repetitions.** Recommendation: 3, with run 1 primary, if the quota left after the 63 allows;
otherwise 1. Decided before the set is opened. Its reference answers should pass the frozen grader
before any model sees the questions.

**Known limits of the solver.** One worker, a fixed seed and a 10 second limit. If the limit is hit it
may return a legal schedule that is not optimal, so repeatability is measured, not guaranteed:
45 single absences solved three times on 2026-12-24 gave identical results, 135 of 135 optimal.

## After the evaluation: the choice of the default model (added 2026-12-27)

The plan above says that the selection table decides when the intervals overlap. By the table Gemini 3.5
Flash-Lite leads, 4.86 against 4.40. Yair chose Nemotron 3.5 Super as the default, for qualitative reasons
that were added after the results were known, among them findings of the holdout. This departs from the
plan and is reported as such: `docs/model_recommendation.md`. Weights, scores and saved runs were not
changed. The failures classified in the report are therefore those of Super.
