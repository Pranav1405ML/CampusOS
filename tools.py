"""Gemini tool declarations and the safe Python dispatch layer."""
from __future__ import annotations

from typing import Any, Callable

from sqlalchemy.exc import SQLAlchemyError

from db import SessionLocal
from queries import (
    check_faculty_availability,
    check_room_availability,
    find_available_rooms,
    get_division_schedule,
)

# Interactions API function tools use JSON-schema-like dictionaries.
# Keep the schemas in sync with the functions below.
TOOL_DECLARATIONS = [
    {
        "type": "function",
        "name": "get_division_schedule",
        "description": "Get the complete timetable for a division on a particular weekday. Use this for questions about what a class/division has scheduled. The day must be a weekday such as MON, TUE, WED, THU, FRI or SAT.",
        "parameters": {
            "type": "object",
            "properties": {
                "division": {"type": "string", "description": "Division name exactly as used in the workbook, for example SY A or SY B."},
                "day": {"type": "string", "description": "Day of week, preferably a three-letter code such as MON or TUE."},
            },
            "required": ["division", "day"],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "check_faculty_availability",
        "description": "Check if one named faculty member has any scheduled event overlapping a period or inclusive period range. Use a faculty abbreviation or a name the database can resolve. If the result says identity is unverified or ambiguous, do not guess.",
        "parameters": {
            "type": "object",
            "properties": {
                "faculty_query": {"type": "string", "description": "Faculty name or abbreviation, e.g. Professor Pramod or PDG."},
                "day": {"type": "string", "description": "Day of week, e.g. MON."},
                "start_period": {"type": "integer", "description": "First period to check, inclusive. For one period, use the same start and end."},
                "end_period": {"type": "integer", "description": "Last period to check, inclusive."},
            },
            "required": ["faculty_query", "day", "start_period", "end_period"],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "check_room_availability",
        "description": "Check if a specific room is assigned to an event during a period or inclusive period range.",
        "parameters": {
            "type": "object",
            "properties": {
                "room_query": {"type": "string", "description": "Exact room code, e.g. H309 or H207B."},
                "day": {"type": "string", "description": "Day of week, e.g. MON."},
                "start_period": {"type": "integer", "description": "First period to check, inclusive."},
                "end_period": {"type": "integer", "description": "Last period to check, inclusive; use the same value for a single period."},
            },
            "required": ["room_query", "day", "start_period", "end_period"],
            "additionalProperties": False,
        },
    },
    {
        "type": "function",
        "name": "find_available_rooms",
        "description": "Find rooms without an assigned event during a period or inclusive period range. Optionally filter by room kind such as LAB or CLASSROOM.",
        "parameters": {
            "type": "object",
            "properties": {
                "day": {"type": "string", "description": "Day of week, e.g. MON."},
                "start_period": {"type": "integer", "description": "First period to check, inclusive."},
                "end_period": {"type": "integer", "description": "Last period to check, inclusive; use the same value for a single period."},
                "room_kind": {"type": "string", "description": "Optional room type filter, normally LAB or CLASSROOM."},
            },
            "required": ["day", "start_period", "end_period"],
            "additionalProperties": False,
        },
    },
]

_TOOL_HANDLERS: dict[str, Callable[..., dict[str, Any]]] = {
    "get_division_schedule": get_division_schedule,
    "check_faculty_availability": check_faculty_availability,
    "check_room_availability": check_room_availability,
    "find_available_rooms": find_available_rooms,
}


def execute_tool(name: str, arguments: Any) -> dict[str, Any]:
    """Execute only whitelisted tools; all SQL is implemented in queries.py."""
    handler = _TOOL_HANDLERS.get(name)
    if handler is None:
        return {"status": "error", "message": f"Unknown tool: {name!r}. No action was executed."}
    if hasattr(arguments, "model_dump"):
        arguments = arguments.model_dump()
    if not isinstance(arguments, dict):
        return {"status": "error", "message": "Tool arguments must be an object."}

    try:
        with SessionLocal() as session:
            return handler(session, **arguments)
    except TypeError as exc:
        return {"status": "error", "message": f"Invalid arguments for {name}: {exc}"}
    except ValueError as exc:
        return {"status": "error", "message": str(exc)}
    except SQLAlchemyError:
        return {
            "status": "error",
            "message": "Database query failed. Check that python setup_db.py completed successfully and DATABASE_URL points to the expected database.",
        }
