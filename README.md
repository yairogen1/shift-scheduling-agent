# Shift Scheduling Agent

An LLM agent for a warehouse shift manager. The manager writes in plain language
("Dana is not available on Tuesday, build next week"), and the agent updates availability,
runs an optimization solver (Google OR-Tools CP-SAT), validates the result against every
rule, and shows the weekly schedule. When no valid schedule exists, it says which
requirement cannot be covered and suggests an option.

Course final project, "LLM & Computer Agents" (Project idea #5 in the course guidelines).

**Team:** Harel Tzafrir, Yair Ogen, Maoz Goldberg.

| | |
|---|---|
| Landing page | https://yairogen1.github.io/shift-scheduling-agent/ |
| Live demo (Streamlit) | https://shift-scheduling-agent.streamlit.app |
| Demo video | https://youtu.be/aeGlGLNa5bM |
| Report | [`docs/report.pdf`](docs/report.pdf) (source: `docs/report.md`) |

The live demo sleeps after a few days without visitors; the first load can take up to a minute.

## Results in one paragraph

The agent was frozen (`b4b9d52`) and both models then ran with the same prompt, tools and grader,
three times per question, graded in code (`eval/grading.py`). The primary measure is run 1 of each
question, because repeats of a question are not independent.

| Set | Model | Run 1 | Wilson 95% | Right in 3 of 3 | All runs |
|---|---|---|---|---|---|
| Development, 63 questions | Gemini 3.5 Flash-Lite | 59/63 | [0.85, 0.98] | 58/63 | 179/189 |
| Development, 63 questions | Nemotron 3.5 Super | 55/63 | [0.77, 0.93] | 50/63 | 171/189 |
| Holdout, 20 hidden questions | Gemini 3.5 Flash-Lite | 17/20 | [0.64, 0.95] | 17/20 | 54/60 |
| Holdout, 20 hidden questions | Nemotron 3.5 Super | 17/20 | [0.64, 0.95] | 16/20 | 54/60 |

The development set is the main evaluation and can be reproduced from this repo. The agent and the
grader were improved with it, so its results may be optimistic. The holdout is a complementary test:
20 new questions about the same warehouse and the same data, written by an author who knew the
development findings. Its conversations are private, so it cannot be reproduced from here. The two sets
are never pooled. The intervals overlap in both, so these questions cannot tell which model is more
accurate.

**Gemini leads the ranking; Super is the default.** Gemini 3.5 Flash-Lite has the higher weighted score
in the selection table, 4.86 against 4.40, mostly because it is faster (median 3.9 s against 12.5 s per
question). The team chose Nemotron 3.5 Super as the default and kept Gemini in the app as the fast
alternative. This is an operational decision that adds qualitative considerations after the quantitative
evaluation: Gemini's date error below, asking before acting on an ambiguous request, and the explanations
and long-conversation behaviour seen in our own hands-on use (an observation, not a test). It is not a statistical conclusion, and no weight or score was changed.
Because the holdout findings were part of the decision, the holdout is not an independent check of it.

Codex, a language model, also reviewed the same holdout conversations with the model and the score of
each one hidden. Execution and answer both right in run 1: Gemini 16/20 [0.58, 0.92], Super 18/20
[0.70, 0.97]. It agreed with the grader on 110 of 120 conversations. Some decisions depend on
interpretation, no person has done this reading, and the official scores are the ones in the table.

**Known faults.** Super failed 18 of its 189 development runs: wrong argument 4 ("next Friday" recorded in
this week without asking), did not call the tool 3, made up the answer 3, empty answers 2, one that fits
none of the course's classes, and 5 that the grader failed wrongly (`super_failure_reading.csv`). Asked to
mark everybody unavailable, it did so for 21 of 22 employees in the draft. When the manager writes that someone "called" and is absent "today", Gemini records
the absence one day early (6 of 6 runs, D01 and D04); Super passed all six. The faults were left as they are, because a fix
would be a new version with no results. Both models have also made changes that nobody should approve unread. The
validation checks the constraints that were entered, not whether they match the request: check the
employee, the date and the shift before you confirm.

Details: `eval/results/final/` (`summary.md`, `failures.md`, `reading.md`, `model_selection.md`),
`eval/holdout_summary.toml` and `docs/model_recommendation.md`. Other files directly under
`eval/results/` (CSP comparison, Monte Carlo, prompt injection, December runs) come from earlier
versions of the agent and are not final results.

## How it works

| Tool | Input | Output |
|---|---|---|
| `get_week` | `week_start`, `employee?`, `date?`, `shift?` | current schedule and availability per day / shift; availability only, with `no_legal_schedule`, when the stored schedule breaks a rule |
| `update_availability` | `employee`, `date`, `shift`, `available` | confirmation (or an error if the name is ambiguous, or only similar to an employee's name) |
| `solve_schedule` | `week_start`, `pins?` | a schedule that meets all constraints, or `infeasible` with the uncovered requirements |
| `validate_schedule` | `week_start` (checks the current schedule) | list of violations (empty when the schedule is valid) |

All computation happens inside the tools (deterministic Python returning JSON).
The model only decides which tool to call, with which arguments, and how to explain the result.

### Scheduling rules
1. Every requirement (day, shift, skill, count) is covered by employees with that skill.
2. An employee works at most one shift per day and at most `max_shifts_per_week`.
3. No morning shift right after a night shift, also across the week boundary (Saturday night
   in one week, Sunday morning in the next), checked against the other week's current schedule.
4. An employee is scheduled only when available.

Mid-week changes: days before "today" (`SchedulingState.today`, from `config.toml` in the app)
already happened, and so did the shifts of today before `now_shift` (the next shift to start;
morning < evening < night). `solve_schedule` keeps all of them exactly as they are; they still
count toward `max_shifts_per_week`, one shift per day and the rest rule, and only what has not
started is re-planned. So a call-off just before the evening shift never moves this morning.

Soft goals (solver objective, in priority order): cover every requirement; change as little
as possible from the current schedule; spread night shifts fairly (minimize max − min nights
among employees who can work nights). The fairness effect is measured by
`python -m scripts.fairness_experiment` → `eval/results/fairness.md`.

## Run locally

Needs Python 3.11.

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env        # then put your API key in .env
python data/generate.py     # regenerates the synthetic data (fixed seed)
pytest                      # runs the tests (no API key needed: the model is faked)
python scripts/smoke_tool_calling.py   # first tool-calling check per model in config.toml
python -m agent.cli         # chat with the agent in the terminal
streamlit run app.py        # the web app (same agent, schedule board, "confirm schedule")
```

### Reproducing the numbers

Without any API call, from the saved conversations:

```bash
python -m eval.recheck eval/results/final            # grades the saved answers again with the current grader
python -m eval.report eval/results/final             # summary.md + accuracy.svg (no folder: the December runs)
python -m scripts.model_selection eval/results/final # the model selection table
python -m scripts.fairness_experiment                # eval/results/fairness.md
python -m scripts.build_landing eval/results/final   # docs/index.html
python3 scripts/pr_counts.py                         # merged PRs per member, from GitHub (needs gh)
python3 scripts/build_report.py                      # docs/report.md -> docs/report.pdf
bash scripts/check_no_keys.sh                        # looks for key patterns in the whole git history
```

`build_report.py` needs the `markdown` package and Google Chrome at its macOS path (`CHROME` in the
script); on another system change that path.

A new run calls the models and uses quota. Give it a new folder: by default the runner does one run per
question, writes to `eval/results/final` and skips what is already saved there.

```bash
python -m eval.run_eval --model "Gemini 3.5 Flash-Lite (Google)" --runs 3 --rpm 10 --out-dir eval/results/rerun
python -m eval.run_eval --model "Nemotron 3.5 Super (OpenRouter free)" --runs 3 --rpm 15 --out-dir eval/results/rerun
python -m eval.report eval/results/rerun
```

When the quota ends the runner stops; the same command with the same folder continues from there. The
189 graded runs took 529 requests for Super and 528 for Gemini, 536 and 550 with repeated attempts.
Quotas, checked 2026-12-24: OpenRouter's free models allow 20 requests a minute and 50 a day, or 1000 a
day after buying $10 of credits (https://openrouter.ai/docs/api-reference/limits); the calls themselves
cost $0. Google shows the limits of its free tier only in the account
(https://aistudio.google.com/docs/rate-limits).

### Choosing the model
Providers and models are listed in `config.toml`. Switching model is a config change, not a
code change. The agent talks to any OpenAI-compatible chat-completions endpoint.

`shown_models` in `config.toml` lists the models that the app offers, the default first. The landing page
and the video read the chosen model from there too. The other `[[models]]` entries are kept to repeat
earlier experiments. A model without a key is marked in the list, and the app starts with the first one
that has a key.

### Environment variables

| Name | Used for |
|---|---|
| `OPENROUTER_API_KEY` | models served by OpenRouter (free tier) |
| `GEMINI_API_KEY` | Gemini models served by Google AI Studio (free tier) |
| `GROQ_API_KEY` | models served by Groq (free tier); listed in `config.toml`, not used in the evaluation |

Values go in `.env` locally and in the hosting platform's Secrets for the live demo. They are never committed.

## Repository layout

```
app.py         Streamlit app: chat, live agent steps, schedule board + employee roster, any week
               (tools/synth.py makes that week's data in memory), confirm / CSV download
ui/            schedule board rendering (schedule_view.py), models the app offers (model_choice.py)
agent/         system prompt, agent loop (tool calling), config loading, terminal CLI
tools/         the agent's four tools, conversation state, data loading
data/          generate.py (seeded synthetic data) and the generated CSVs
eval/          questions.jsonl (63 questions), grading.py, run_eval.py, regrade.py, report.py, results/
scripts/       model selection, fairness experiment, landing page build, key scan, smoke test
docs/          landing page (GitHub Pages), report.md + report.pdf, model_recommendation.md, architecture.svg
video/         Remotion project that renders the demo video
tests/         pytest tests (tools, agent loop, grading, eval runner, UI, landing page)
config.toml    providers and models (switching model = editing this file)
CLAUDE.md      instructions for the AI coding assistant used to build this project
```

## Team workflow

No direct commits to `main`. Every change goes through a branch and a Pull Request that another team member reviews and approves.
