## What changed and why
<!-- one or two sentences -->

## Review checklist (session 8)
- [ ] `ruff check .` and `pytest` pass locally (paste the last line of pytest).
- [ ] **Tests were not weakened:** if a file under `tests/` changed, every changed expected value
      comes from the spec (README "Scheduling rules" / `tests/CASES.md`), not from running the code.
- [ ] No new `skip`, `xfail` or deleted test without a reason written next to it.
- [ ] No hard-coded answer that matches a test input (e.g. `if week == "2027-01-03": ...`).
- [ ] New code: the new tests were run red first and failed with `NotImplementedError`:
      `EMPTY_IMPL=<module>:<function> pytest tests/<new test file>` (paste the output).
- [ ] Changed `tools/validate.py`: `python -m scripts.mutation_check` still kills every mutant.
- [ ] No API key, `.env` or personal data in the diff.
