"""Parse and validate Claude's flat Excel workbook before database writes."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from openpyxl import load_workbook


@dataclass(frozen=True)
class ParsedWorkbook:
    faculty: list[dict[str, Any]]
    rooms: list[dict[str, Any]]
    entries: list[dict[str, Any]]
    warnings: list[str]


def _text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    result = str(value).strip()
    return result or None


def _header_key(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(value or "").lower())


def _column_map(sheet) -> dict[str, int]:
    return {_header_key(value): idx for idx, value in enumerate(next(sheet.iter_rows(min_row=1, max_row=1, values_only=True))) if value is not None}


def _require_columns(sheet, required: dict[str, str]) -> dict[str, int]:
    columns = _column_map(sheet)
    found: dict[str, int] = {}
    missing: list[str] = []
    for canonical, display in required.items():
        key = _header_key(canonical)
        if key not in columns:
            missing.append(display)
        else:
            found[canonical] = columns[key]
    if missing:
        raise ValueError(
            f"Sheet '{sheet.title}' is missing required column(s): {', '.join(missing)}. "
            f"Found headers: {list(columns.keys())}"
        )
    return found


def _value(row: tuple, columns: dict[str, int], name: str) -> Any:
    idx = columns.get(name)
    return row[idx] if idx is not None and idx < len(row) else None


def _period(value: Any, label: str, excel_row: int) -> int:
    raw = _text(value)
    if raw is None:
        raise ValueError(f"Timetable row {excel_row}: '{label}' is blank.")
    try:
        number = float(raw)
        if not number.is_integer():
            raise ValueError
        result = int(number)
    except (TypeError, ValueError):
        raise ValueError(f"Timetable row {excel_row}: '{label}' must be a whole period number; got {raw!r}.") from None
    if result < 1:
        raise ValueError(f"Timetable row {excel_row}: '{label}' must be at least 1; got {result}.")
    return result


def _day(value: Any, excel_row: int) -> str:
    raw = (_text(value) or "").upper().strip()
    aliases = {
        "MON": "MON", "MONDAY": "MON",
        "TUE": "TUE", "TUES": "TUE", "TUESDAY": "TUE",
        "WED": "WED", "WEDNESDAY": "WED",
        "THU": "THU", "THUR": "THU", "THURSDAY": "THU",
        "FRI": "FRI", "FRIDAY": "FRI",
        "SAT": "SAT", "SATURDAY": "SAT",
        "SUN": "SUN", "SUNDAY": "SUN",
    }
    if raw not in aliases:
        raise ValueError(f"Timetable row {excel_row}: unknown day {raw!r}.")
    return aliases[raw]


def _verified_faculty(full_name: str) -> bool:
    upper = full_name.strip().upper()
    return not (upper.startswith("CHECK:") or upper in {"UNKNOWN", "TBD", "TO VERIFY"})


def parse_workbook(path: str | Path) -> ParsedWorkbook:
    """Read Timetable, Faculty and Rooms, then validate all references.

    This function performs no database writes. Structural errors raise ValueError
    before setup_db.py can replace the current imported records.
    """
    path = Path(path).expanduser().resolve()
    if not path.exists():
        raise FileNotFoundError(f"Excel workbook not found: {path}")

    workbook = load_workbook(path, read_only=True, data_only=True)
    required_sheets = {"Timetable", "Faculty", "Rooms"}
    missing_sheets = required_sheets.difference(workbook.sheetnames)
    if missing_sheets:
        raise ValueError(
            f"Workbook is missing sheet(s): {', '.join(sorted(missing_sheets))}. "
            f"Found: {workbook.sheetnames}"
        )

    warnings: list[str] = []
    faculty_rows: list[dict[str, Any]] = []
    room_rows: list[dict[str, Any]] = []
    timetable_rows: list[dict[str, Any]] = []

    # Faculty directory
    faculty_sheet = workbook["Faculty"]
    faculty_columns = _require_columns(faculty_sheet, {"Abbr": "Abbr", "Full name": "Full name"})
    faculty_by_abbr: dict[str, dict[str, Any]] = {}
    for excel_row, row in enumerate(faculty_sheet.iter_rows(min_row=2, values_only=True), start=2):
        abbr = _text(_value(row, faculty_columns, "Abbr"))
        full_name = _text(_value(row, faculty_columns, "Full name"))
        if abbr is None and full_name is None:
            continue
        if not abbr or not full_name:
            raise ValueError(f"Faculty row {excel_row}: both Abbr and Full name are required.")
        abbr = abbr.upper()
        if abbr in faculty_by_abbr:
            raise ValueError(f"Faculty row {excel_row}: duplicate abbreviation {abbr!r}.")
        verified = _verified_faculty(full_name)
        faculty_by_abbr[abbr] = {"abbr": abbr, "full_name": full_name, "verified": verified}
        faculty_rows.append(faculty_by_abbr[abbr])
        if not verified:
            warnings.append(f"Faculty abbreviation {abbr} has an unresolved name: {full_name}")

    # Room directory
    rooms_sheet = workbook["Rooms"]
    room_columns = _require_columns(rooms_sheet, {"Room code": "Room code", "Kind": "Kind"})
    room_by_code: dict[str, dict[str, Any]] = {}
    for excel_row, row in enumerate(rooms_sheet.iter_rows(min_row=2, values_only=True), start=2):
        code = _text(_value(row, room_columns, "Room code"))
        kind = _text(_value(row, room_columns, "Kind"))
        if code is None and kind is None:
            continue
        if not code:
            raise ValueError(f"Rooms row {excel_row}: Room code is required.")
        code = code.upper()
        if code in room_by_code:
            raise ValueError(f"Rooms row {excel_row}: duplicate room code {code!r}.")
        record = {"code": code, "kind": (kind or "UNKNOWN").upper()}
        room_by_code[code] = record
        room_rows.append(record)

    # Schedule entries
    timetable_sheet = workbook["Timetable"]
    timetable_columns = _require_columns(
        timetable_sheet,
        {
            "Division": "Division", "Day": "Day", "From Period": "From Period",
            "To Period": "To Period", "Type": "Type", "Subject": "Subject",
            "Faculty": "Faculty", "Room": "Room",
        },
    )
    # Batch and Note are optional in case a later flat workbook omits them.
    headers = _column_map(timetable_sheet)
    for optional in ("Batch", "Note"):
        if _header_key(optional) in headers:
            timetable_columns[optional] = headers[_header_key(optional)]

    seen_schedule_rows: set[tuple] = set()
    for excel_row, row in enumerate(timetable_sheet.iter_rows(min_row=2, values_only=True), start=2):
        if not any(_text(value) for value in row):
            continue

        division = _text(_value(row, timetable_columns, "Division"))
        if not division:
            raise ValueError(f"Timetable row {excel_row}: Division is required.")
        division = re.sub(r"\s+", " ", division).upper()
        day = _day(_value(row, timetable_columns, "Day"), excel_row)
        start_period = _period(_value(row, timetable_columns, "From Period"), "From Period", excel_row)
        end_period = _period(_value(row, timetable_columns, "To Period"), "To Period", excel_row)
        if end_period < start_period:
            raise ValueError(
                f"Timetable row {excel_row}: To Period ({end_period}) is before From Period ({start_period})."
            )
        activity_type = (_text(_value(row, timetable_columns, "Type")) or "").upper()
        subject = _text(_value(row, timetable_columns, "Subject"))
        faculty_abbr = _text(_value(row, timetable_columns, "Faculty"))
        room_code = _text(_value(row, timetable_columns, "Room"))
        batch = _text(_value(row, timetable_columns, "Batch"))
        note = _text(_value(row, timetable_columns, "Note"))

        if not activity_type:
            raise ValueError(f"Timetable row {excel_row}: Type is required.")
        if not subject:
            raise ValueError(f"Timetable row {excel_row}: Subject is required.")
        faculty_abbr = faculty_abbr.upper() if faculty_abbr else None
        room_code = room_code.upper() if room_code else None
        if faculty_abbr and faculty_abbr not in faculty_by_abbr:
            raise ValueError(
                f"Timetable row {excel_row}: faculty abbreviation {faculty_abbr!r} is not present in Faculty sheet."
            )
        if room_code and room_code not in room_by_code:
            raise ValueError(
                f"Timetable row {excel_row}: room code {room_code!r} is not present in Rooms sheet."
            )

        record = {
            "division": division,
            "day": day,
            "start_period": start_period,
            "end_period": end_period,
            "activity_type": activity_type,
            "subject": subject,
            "faculty_abbr": faculty_abbr,
            "room_code": room_code,
            "batch": batch,
            "note": note,
        }
        signature = tuple(record[key] for key in (
            "division", "day", "start_period", "end_period", "activity_type", "subject",
            "faculty_abbr", "room_code", "batch", "note",
        ))
        if signature in seen_schedule_rows:
            raise ValueError(f"Timetable row {excel_row}: duplicate schedule entry detected: {signature!r}")
        seen_schedule_rows.add(signature)
        timetable_rows.append(record)

    workbook.close()
    if not timetable_rows:
        raise ValueError("No timetable entries were found; refusing to import an empty schedule.")
    if not faculty_rows:
        raise ValueError("No faculty rows were found; refusing to import an empty faculty directory.")
    if not room_rows:
        raise ValueError("No room rows were found; refusing to import an empty room directory.")

    return ParsedWorkbook(
        faculty=faculty_rows,
        rooms=room_rows,
        entries=timetable_rows,
        warnings=warnings,
    )
