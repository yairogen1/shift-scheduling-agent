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
| Demo video | https://youtu.be/tmJHUp013ew |
| Report | [`docs/report.pdf`](docs/report.pdf) (source: `docs/report.md`) |

The live demo sleeps after a few days without visitors; the first load can take up to a minute.

## Results in one paragraph

The same agent, prompt and tools were run on 53 pre-written questions in 9 categories, three
times each (R = 3, 159 runs per model), and every run was graded in code (`eval/grading.py`).
Nemotron 3.5 Super: 154/159, Wilson 95% [0.93, 0.99]. Nemotron 3 Ultra: 151/159, [0.90, 0.97].
The intervals overlap, so accuracy alone does not separate them; Super was chosen on the
weighted score (faster, same Hebrew and cost). Details: `eval/results/summary.md` and
`eval/results/model_selection.md`.

## How it works

| Tool | Input | Output |
|---|---|---|
| `get_week` | `week_start`, `employee?`, `date?`, `shift?` | current schedule and availability per day / shift |
| `update_availability` | `employee`, `date`, `shift`, `available` | confirmation (or an error if the name is ambiguous) |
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
already happened. `solve_schedule` keeps them exactly as they are; they still count toward
`max_shifts_per_week` and the rest rule, and only the remaining days are re-planned.

Soft goals (solver objective, in priority order): cover every requirement; change as little
as possible from the current schedule; spread night shifts fairly (minimize max − min nights
among employees who can work nights). The fairness effect is measured by
`python -m scripts.fairness_experiment` → `eval/results/fairness.md`.

## Run locally

```bash
python3 -m venv .venv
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

```bash
python -m eval.run_eval --model "Nemotron 3.5 Super (OpenRouter free)"   # resumes where it stopped
python -m eval.run_eval --model "Nemotron 3 Ultra (OpenRouter free)"
python -m eval.report                    # eval/results/summary.md + accuracy.svg
python -m scripts.model_selection        # eval/results/model_selection.md
python -m scripts.fairness_experiment    # eval/results/fairness.md (no API calls)
python -m scripts.build_landing          # rebuilds docs/index.html from the results
bash scripts/check_no_keys.sh            # scans the whole git history for API keys
```

A full evaluation run is about 450 requests per model. The OpenRouter free tier allows 50
requests a day (1000 after a one-time $10 credit purchase), and failed requests count too.

### Choosing the model
Providers and models are listed in `config.toml`. Switching model is a config change, not a
code change. The agent talks to any OpenAI-compatible chat-completions endpoint.

### Environment variables

| Name | Used for |
|---|---|
| `OPENROUTER_API_KEY` | models served by OpenRouter (free tier) |
| `GROQ_API_KEY` | models served by Groq (free tier); listed in `config.toml`, not used in the evaluation |

Values go in `.env` locally and in the hosting platform's Secrets for the live demo. They are never committed.

## Repository layout

```
app.py         Streamlit app: chat, live agent steps, schedule board + employee roster, any week
               (tools/synth.py makes that week's data in memory), confirm / CSV download
ui/            schedule board rendering (schedule_view.py)
agent/         system prompt, agent loop (tool calling), config loading, terminal CLI
tools/         the agent's four tools, conversation state, data loading
data/          generate.py (seeded synthetic data) and the generated CSVs
eval/          questions.jsonl (53 questions), grading.py, run_eval.py, report.py, results/
scripts/       model selection, fairness experiment, landing page build, key scan, smoke test
docs/          landing page (GitHub Pages), report.md, architecture.svg
video/         Remotion project that renders the demo video
tests/         pytest tests (tools, agent loop, grading, eval runner, UI, landing page)
config.toml    providers and models (switching model = editing this file)
CLAUDE.md      instructions for the AI coding assistant used to build this project
```

## Team workflow

No direct commits to `main`. Every change goes through a branch and a Pull Request that another team member reviews and approves.
