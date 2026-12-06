# Shift Scheduling Agent

An LLM agent for a warehouse shift manager. The manager writes in plain language
("Dana is not available on Tuesday, build next week"), and the agent updates availability,
runs an optimization solver (Google OR-Tools CP-SAT), validates the result against every
rule, and shows the weekly schedule. When no valid schedule exists, it says which
requirement cannot be covered and suggests an option.

Course final project, "LLM & Computer Agents" (Project idea #5 in the course guidelines).

> **Status:** work in progress.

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
3. No morning shift right after a night shift.
4. An employee is scheduled only when available.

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
```

### Choosing the model
Providers and models are listed in `config.toml`. Switching model is a config change, not a
code change. The agent talks to any OpenAI-compatible chat-completions endpoint.

### Environment variables

| Name | Used for |
|---|---|
| `OPENROUTER_API_KEY` | models served by OpenRouter (free tier) |
| `GROQ_API_KEY` | models served by Groq (free tier) |

Values go in `.env` locally and in the hosting platform's Secrets for the live demo. They are never committed.

## Repository layout

```
data/          generate.py (seeded synthetic data) and the generated CSVs
tools/         the agent's four tools
agent/         system prompt, agent loop (tool calling), config loading, terminal CLI
scripts/       smoke_tool_calling.py
tests/         pytest tests for the tools
CLAUDE.md      instructions for the AI coding assistant used to build this project
```

## Team workflow

No direct commits to `main`. Every change goes through a branch and a Pull Request that another team member reviews and approves.
