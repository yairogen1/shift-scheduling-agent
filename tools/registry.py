"""The agent's four tools: JSON schemas for the model, and a dispatcher that never raises."""

from __future__ import annotations

import json
from collections.abc import Callable

from tools.availability import get_week, update_availability
from tools.solver import solve_schedule
from tools.state import SchedulingState
from tools.validate import validate_schedule

_DATE = {"type": "string", "description": "ISO date, e.g. 2027-01-05"}
_WEEK = {"type": "string", "description": "ISO date of the Sunday that starts the week"}
_SHIFT = {"type": "string", "enum": ["morning", "evening", "night"]}

TOOL_SCHEMAS = [
    {"type": "function", "function": {
        "name": "get_week",
        "description": "Read the current schedule and availability for a week. Use it to answer "
                       "'who works when' questions and before changing anything. "
                       "Filters are optional.",
        "parameters": {"type": "object", "properties": {
            "week_start": _WEEK,
            "employee": {"type": "string", "description": "employee id (E01) or name"},
            "date": _DATE, "shift": _SHIFT},
            "required": ["week_start"]}}},
    {"type": "function", "function": {
        "name": "update_availability",
        "description": "Mark an employee available or unavailable for one shift or a whole day "
                       "(shift='all'). If the name is ambiguous or unknown it returns candidates "
                       "(candidates / did_you_mean): ask the user which one, do not guess.",
        "parameters": {"type": "object", "properties": {
            "employee": {"type": "string", "description": "employee id (E01) or name"},
            "date": _DATE,
            "available": {"type": "boolean"},
            "shift": {"type": "string", "enum": ["morning", "evening", "night", "all"]}},
            "required": ["employee", "date", "available"]}}},
    {"type": "function", "function": {
        "name": "solve_schedule",
        "description": "Build the week's schedule with the optimization solver. Never build a "
                       "schedule yourself. Returns status 'ok' with the changes, or 'infeasible' "
                       "with the uncovered requirements and why each candidate could not be used. "
                       "Use pins to force specific employee/shift assignments the user asked for.",
        "parameters": {"type": "object", "properties": {
            "week_start": _WEEK,
            "pins": {"type": "array", "items": {"type": "object", "properties": {
                "employee_id": {"type": "string"}, "date": _DATE, "shift": _SHIFT},
                "required": ["employee_id", "date", "shift"]}}},
            "required": ["week_start"]}}},
    {"type": "function", "function": {
        "name": "validate_schedule",
        "description": "Check the week's current schedule against every rule. Returns the list of "
                       "violations (empty means valid). Run it before presenting a schedule.",
        "parameters": {"type": "object", "properties": {"week_start": _WEEK},
                       "required": ["week_start"]}}},
]

_FUNCS: dict[str, Callable[..., dict]] = {
    "get_week": get_week,
    "update_availability": update_availability,
    "solve_schedule": solve_schedule,
    "validate_schedule": validate_schedule,
}


def call_tool(state: SchedulingState, name: str, arguments: str | dict) -> dict:
    """Run a tool by name with model-supplied arguments. Errors come back as {"error": ...}."""
    if name not in _FUNCS:
        return {"error": f"unknown tool '{name}'. Available: {sorted(_FUNCS)}"}
    try:
        args = json.loads(arguments) if isinstance(arguments, str) else dict(arguments or {})
    except json.JSONDecodeError as exc:
        return {"error": f"arguments are not valid JSON: {exc}"}
    try:
        return _FUNCS[name](state, **args)
    except TypeError as exc:  # missing / unexpected argument
        return {"error": f"bad arguments for {name}: {exc}"}
    except Exception as exc:  # noqa: BLE001 - a tool must never crash the agent loop
        return {"error": f"{name} failed: {type(exc).__name__}: {exc}"}
