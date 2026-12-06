# Instructions for AI coding assistants (Claude Code / Cursor / ChatGPT)

## Project
LLM agent for a warehouse shift manager: natural-language requests → availability updates →
OR-Tools CP-SAT solver → validated weekly schedule. Single agent, exactly 4 tools.
Spec: `README.md` ("How it works" and "Scheduling rules"). Those two sections are the contract.

## Hard rules
- Tools are pure, deterministic Python functions in `tools/`. They return JSON-serializable dicts.
  On any bad input they return `{"error": "<plain explanation>"}` and never raise to the caller.
- All arithmetic and scheduling logic lives in tools, never in prompts or in model output.
- `validate_schedule` is the single source of truth for "is this schedule valid". The solver's
  output must pass it; tests must use it.
- The agent may write data (availability changes, confirmed schedules) only to `data/runtime/`,
  and only after the user confirms in the UI. Never modify `data/*.csv` at runtime.
- Never hardcode an API key, model name or provider URL in code. They come from config / env.
- Python 3.11, standard library + packages in `requirements.txt` only. Ask before adding a dependency.

## Conventions
- Day names and dates: ISO dates (`2027-01-03`); weeks start on Sunday.
- Shift ids: `morning`, `evening`, `night`. Skill ids: `forklift`, `picker`, `supervisor`.
- Employees are referenced by `employee_id` (`E01`…). Names may be duplicated, so name lookup
  must return all candidates when ambiguous.
- UI text is Hebrew (RTL); code, identifiers, comments and commit messages are English.

## Workflow
- Never commit to `main`. Branch names: `feat/…`, `fix/…`, `chore/…`, `eval/…`, `docs/…`.
- Commit messages say what changed and why. "update" / "fix" alone are not acceptable.
- Run `ruff check .` and `pytest` before every commit.
