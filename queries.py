"""Deterministic database queries exposed through tools.py."""
from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from models import Faculty, Room, TimetableEntry

DAYS = {"MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"}
_HONORIFICS = {"mr", "mrs", "ms", "miss", "dr", "prof", "professor", "sir", "madam", "faculty", "instructor"}


def _normalize(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.lower()).strip()


def _name_tokens(value: str) -> set[str]:
    return {token for token in _normalize(value).split() if token not in _HONORIFICS}


def _normalized_day(day: str) -> str:
    raw = (day or "").strip().upper()
    aliases = {
        "MONDAY": "MON", "TUESDAY": "TUE", "WEDNESDAY": "WED",
        "THURSDAY": "THU", "FRIDAY": "FRI", "SATURDAY": "SAT", "SUNDAY": "SUN",
        "MON": "MON", "TUE": "TUE", "TUES": "TUE", "WED": "WED", "THU": "THU",
        "THUR": "THU", "FRI": "FRI", "SAT": "SAT", "SUN": "SUN",
    }
    if raw not in aliases:
        raise ValueError(f"Unknown day {day!r}. Use MON, TUE, WED, THU, FRI or SAT.")
    result = aliases[raw]
    if result not in DAYS:
        raise ValueError(f"Unsupported day {day!r}.")
    return result


def _validate_period_range(start_period: int, end_period: int) -> tuple[int, int]:
    try:
        start = int(start_period)
        end = int(end_period)
    except (TypeError, ValueError):
        raise ValueError("Periods must be whole numbers, for example start_period=3 and end_period=3.") from None
    if start < 1 or end < start:
        raise ValueError("Periods must be positive and end_period must be greater than or equal to start_period.")
    return start, end


def _overlapping_entries(session: Session, day: str, start_period: int, end_period: int):
    return list(session.scalars(
        select(TimetableEntry)
        .where(
            TimetableEntry.day == day,
            TimetableEntry.start_period <= end_period,
            TimetableEntry.end_period >= start_period,
        )
        .order_by(TimetableEntry.start_period, TimetableEntry.end_period, TimetableEntry.division)
    ).all())


def _entry_dict(session: Session, entry: TimetableEntry) -> dict[str, Any]:
    faculty_name = None
    faculty_verified = None
    faculty_abbr = None
    if entry.faculty_id:
        faculty = session.get(Faculty, entry.faculty_id)
        if faculty:
            faculty_abbr = faculty.abbr
            faculty_name = faculty.full_name
            faculty_verified = faculty.verified
    return {
        "division": entry.division,
        "day": entry.day,
        "start_period": entry.start_period,
        "end_period": entry.end_period,
        "activity_type": entry.activity_type,
        "subject": entry.subject,
        "faculty_id": entry.faculty_id,
        "faculty_abbr": faculty_abbr,
        "faculty_name": faculty_name,
        "faculty_name_verified": faculty_verified,
        "room_code": entry.room_code,
        "batch": entry.batch,
        "note": entry.note,
    }


def _render_entry(entry: dict[str, Any]) -> str:
    periods = f"P{entry['start_period']}" if entry["start_period"] == entry["end_period"] else f"P{entry['start_period']}-P{entry['end_period']}"
    faculty = entry.get("faculty_abbr") or "no faculty listed"
    if entry.get("faculty_abbr") and entry.get("faculty_name_verified"):
        faculty += f" ({entry['faculty_name']})"
    elif entry.get("faculty_abbr"):
        faculty += " (name mapping unverified)"
    room = entry.get("room_code") or "no room listed"
    batch = f", batch {entry['batch']}" if entry.get("batch") else ""
    return f"{periods}: {entry['subject']} [{entry['activity_type']}], {faculty}, room {room}{batch}"


def get_division_schedule(session: Session, division: str, day: str) -> dict[str, Any]:
    """Return every timetable item for one division on one day."""
    if not division or not division.strip():
        raise ValueError("division is required, e.g. 'SY A'.")
    normalized_division = re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9]+", " ", division.upper())).strip()
    normalized_day = _normalized_day(day)
    rows = list(session.scalars(
        select(TimetableEntry)
        .where(TimetableEntry.division == normalized_division, TimetableEntry.day == normalized_day)
        .order_by(TimetableEntry.start_period, TimetableEntry.end_period, TimetableEntry.batch, TimetableEntry.subject)
    ).all())
    entries = [_entry_dict(session, row) for row in rows]
    return {
        "division": normalized_division,
        "day": normalized_day,
        "count": len(entries),
        "entries": entries,
        "summary": [ _render_entry(item) for item in entries ],
        "message": "No timetable entries found for that division and day." if not entries else "Schedule retrieved from the database.",
    }


def _resolve_faculty(session: Session, query: str) -> tuple[Faculty | None, list[Faculty]]:
    if not query or not query.strip():
        raise ValueError("faculty_query is required; provide a name or abbreviation.")
    raw = query.strip()
    abbreviation = re.sub(r"[^A-Za-z0-9]+", "", raw).upper()
    exact_abbr = session.scalar(select(Faculty).where(Faculty.abbr == abbreviation))
    if exact_abbr:
        return exact_abbr, [exact_abbr]

    query_norm = _normalize(raw)
    query_tokens = _name_tokens(raw)
    people = list(session.scalars(select(Faculty).order_by(Faculty.abbr)).all())

    exact_name = [person for person in people if _normalize(person.full_name) == query_norm]
    if len(exact_name) == 1:
        return exact_name[0], exact_name
    if exact_name:
        return None, exact_name

    matches: list[Faculty] = []
    for person in people:
        name_norm = _normalize(person.full_name)
        name_tokens = _name_tokens(person.full_name)
        if query_norm and query_norm in name_norm:
            matches.append(person)
        elif query_tokens and query_tokens.issubset(name_tokens):
            matches.append(person)

    # A single distinctive name token such as "Pramod" is useful; multiple
    # matches are intentionally returned as ambiguous instead of guessed.
    if len(matches) == 1:
        return matches[0], matches
    return None, matches


def _faculty_resolution_error(query: str, candidates: list[Faculty]) -> dict[str, Any]:
    if not candidates:
        return {
            "status": "not_found",
            "faculty_query": query,
            "message": "No faculty record matched that query. Try the faculty abbreviation from the workbook or a fuller name.",
        }
    return {
        "status": "ambiguous",
        "faculty_query": query,
        "candidates": [{"abbr": person.abbr, "full_name": person.full_name, "verified": person.verified} for person in candidates],
        "message": "Multiple faculty records may match. Ask the user to clarify; do not guess.",
    }


def check_faculty_availability(
    session: Session, faculty_query: str, day: str, start_period: int, end_period: int
) -> dict[str, Any]:
    """Check a faculty member over an inclusive range of timetable periods."""
    normalized_day = _normalized_day(day)
    start, end = _validate_period_range(start_period, end_period)
    faculty, candidates = _resolve_faculty(session, faculty_query)
    if faculty is None:
        return _faculty_resolution_error(faculty_query, candidates)
    if not faculty.verified:
        return {
            "status": "unverified_identity",
            "abbr": faculty.abbr,
            "workbook_name": faculty.full_name,
            "day": normalized_day,
            "start_period": start,
            "end_period": end,
            "message": "This faculty abbreviation has an unresolved name in the workbook. Confirm the correct person before using this result as a person-specific availability answer.",
        }

    conflicts = list(session.scalars(
        select(TimetableEntry)
        .where(
            TimetableEntry.faculty_id == faculty.id,
            TimetableEntry.day == normalized_day,
            TimetableEntry.start_period <= end,
            TimetableEntry.end_period >= start,
        )
        .order_by(TimetableEntry.start_period, TimetableEntry.division)
    ).all())
    entries = [_entry_dict(session, row) for row in conflicts]
    return {
        "status": "busy" if entries else "available",
        "faculty": {"abbr": faculty.abbr, "full_name": faculty.full_name},
        "day": normalized_day,
        "start_period": start,
        "end_period": end,
        "conflicts": entries,
        "summary": [_render_entry(item) for item in entries],
        "message": "Faculty has a scheduled event overlapping that period range." if entries else "No scheduled timetable event was found for this faculty member in that period range.",
    }


def _resolve_room(session: Session, room_query: str) -> tuple[Room | None, list[Room]]:
    if not room_query or not room_query.strip():
        raise ValueError("room_query is required; provide a room code such as H309.")
    raw = room_query.strip().upper()
    exact = session.get(Room, re.sub(r"\s+", "", raw))
    if exact:
        return exact, [exact]
    candidates = list(session.scalars(select(Room).where(Room.code.ilike(f"%{raw}%")).order_by(Room.code)).all())
    if len(candidates) == 1:
        return candidates[0], candidates
    return None, candidates


def check_room_availability(
    session: Session, room_query: str, day: str, start_period: int, end_period: int
) -> dict[str, Any]:
    """Check whether a room is assigned to any event over a period range."""
    normalized_day = _normalized_day(day)
    start, end = _validate_period_range(start_period, end_period)
    room, candidates = _resolve_room(session, room_query)
    if room is None:
        return {
            "status": "not_found" if not candidates else "ambiguous",
            "room_query": room_query,
            "candidates": [{"code": item.code, "kind": item.kind} for item in candidates],
            "message": "No unique room matched. Use the exact room code.",
        }
    conflicts = list(session.scalars(
        select(TimetableEntry)
        .where(
            TimetableEntry.room_code == room.code,
            TimetableEntry.day == normalized_day,
            TimetableEntry.start_period <= end,
            TimetableEntry.end_period >= start,
        )
        .order_by(TimetableEntry.start_period, TimetableEntry.division)
    ).all())
    entries = [_entry_dict(session, row) for row in conflicts]
    return {
        "status": "busy" if entries else "available",
        "room": {"code": room.code, "kind": room.kind},
        "day": normalized_day,
        "start_period": start,
        "end_period": end,
        "conflicts": entries,
        "summary": [_render_entry(item) for item in entries],
        "message": "Room has an event assigned during that period range." if entries else "No event is assigned to this room during that period range.",
    }


def find_available_rooms(
    session: Session, day: str, start_period: int, end_period: int, room_kind: str | None = None
) -> dict[str, Any]:
    """List rooms with no event assigned during the requested period range."""
    normalized_day = _normalized_day(day)
    start, end = _validate_period_range(start_period, end_period)
    kind = (room_kind or "").strip().upper()
    if kind in {"CLASSROOMS", "CLASS ROOM", "CLASS ROOMS", "LECTURE ROOM", "LECTURE ROOMS"}:
        kind = "CLASSROOM"
    if kind in {"LABS", "LABORATORY", "LABORATORIES"}:
        kind = "LAB"

    rooms = list(session.scalars(select(Room).order_by(Room.code)).all())
    if kind:
        rooms = [room for room in rooms if room.kind.upper() == kind]
    scheduled = _overlapping_entries(session, normalized_day, start, end)
    occupied_codes = {entry.room_code for entry in scheduled if entry.room_code}
    available = [{"code": room.code, "kind": room.kind} for room in rooms if room.code not in occupied_codes]
    return {
        "status": "ok",
        "day": normalized_day,
        "start_period": start,
        "end_period": end,
        "room_kind_filter": kind or None,
        "count": len(available),
        "rooms": available,
        "message": "Rooms listed have no event assigned during that period range. This only checks the current imported workbook.",
    }
