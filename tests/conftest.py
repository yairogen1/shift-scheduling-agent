"""Red stage of TDD (session 8): run new tests against an empty version of the code.

    EMPTY_IMPL=tools.solver:solve_schedule pytest tests/test_new_thing.py

Every target (comma-separated `module:function`) is replaced by a stub that raises
NotImplementedError, everywhere it was imported. A new test that still PASSES in this run is
vacuous (it checks nothing) and must be fixed before asking for the implementation.
A new test must also fail for the right reason: NotImplementedError, not an import error.
"""

import importlib
import os
import sys

import pytest


def pytest_configure(config):
    """Mutation testing: MUTANT=m3 swaps in one hand-written bug in tools/validate.py before any
    test module imports it (see scripts/mutation_check.py)."""
    mutant = os.getenv("MUTANT")
    if mutant:
        import tools.validate
        from scripts.mutation_check import mutated_source

        exec(compile(mutated_source(mutant), tools.validate.__file__, "exec"),
             tools.validate.__dict__)


def _stub(*args, **kwargs):
    raise NotImplementedError("EMPTY_IMPL stub")


@pytest.fixture(autouse=True)
def empty_impl(monkeypatch):
    targets = [t for t in os.getenv("EMPTY_IMPL", "").split(",") if t.strip()]
    for target in targets:
        module_name, _, func_name = target.strip().partition(":")
        original = getattr(importlib.import_module(module_name), func_name)
        for module in list(sys.modules.values()):
            for attr, value in list(getattr(module, "__dict__", {}).items()):
                if value is original:
                    monkeypatch.setattr(module, attr, _stub)
    yield
