"""One-command database setup/import for the timetable agent."""
from __future__ import annotations

import argparse
import os
from pathlib import Path

from sqlalchemy import delete, select

from db import SessionLocal, create_tables
from excel_ingestion import parse_workbook
from models import Faculty, Room, TimetableEntry

PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_EXCEL = PROJECT_DIR / "data" / "SY_timetable_flat.xlsx"


def import_workbook(excel_path: Path, validate_only: bool = False) -> None:
    # Parse/validate the entire workbook before touching imported records.
    parsed = parse_workbook(excel_path)

    print(f"Validated workbook: {excel_path.resolve()}")
    print(f"  Faculty: {len(parsed.faculty)}")
    print(f"  Rooms:   {len(parsed.rooms)}")
    print(f"  Events:  {len(parsed.entries)}")
    if parsed.warnings:
        print("\nWarnings (these records will be imported but must not be treated as verified names):")
        for warning in parsed.warnings:
            print(f"  - {warning}")
    if validate_only:
        print("\nValidation passed. Database was not changed.")
        return

    create_tables()
    # Replace only these MVP import tables in one transaction. If any insert fails,
    # rollback restores the old data instead of leaving a half-imported timetable.
    with SessionLocal() as session:
        try:
            with session.begin():
                # Keep canonical IDs stable across repeated imports by retaining
                # the old ID for every abbreviation that already exists.
                old_faculty_ids = {
                    person.abbr: person.id
                    for person in session.scalars(select(Faculty)).all()
                }
                numeric_ids = [
                    int(person_id[3:])
                    for person_id in old_faculty_ids.values()
                    if person_id.startswith("FAC") and person_id[3:].isdigit()
                ]
                next_number = max(numeric_ids, default=0) + 1
                faculty_id_by_abbr: dict[str, str] = {}
                faculty_records = []
                used_ids = set(old_faculty_ids.values())

                for row in parsed.faculty:
                    faculty_id = old_faculty_ids.get(row["abbr"])
                    if faculty_id is None:
                        while f"FAC{next_number:04d}" in used_ids:
                            next_number += 1
                        faculty_id = f"FAC{next_number:04d}"
                        used_ids.add(faculty_id)
                        next_number += 1
                    faculty_id_by_abbr[row["abbr"]] = faculty_id
                    faculty_records.append(Faculty(id=faculty_id, **row))

                schedule_records = []
                for row in parsed.entries:
                    entry = dict(row)
                    faculty_abbr = entry.pop("faculty_abbr")
                    entry["faculty_id"] = faculty_id_by_abbr.get(faculty_abbr) if faculty_abbr else None
                    schedule_records.append(TimetableEntry(**entry))

                session.execute(delete(TimetableEntry))
                session.execute(delete(Faculty))
                session.execute(delete(Room))
                session.add_all(faculty_records)
                session.add_all(Room(**row) for row in parsed.rooms)
                session.flush()  # Ensure FK parent records exist before schedule rows.
                session.add_all(schedule_records)
        except Exception:
            session.rollback()
            raise

    print("\nImport completed successfully. Existing imported timetable records were replaced.")
    print("You can now run: python agent.py")


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate and ingest the flat timetable workbook.")
    parser.add_argument(
        "--excel",
        type=Path,
        default=Path(os.getenv("EXCEL_PATH", str(DEFAULT_EXCEL))),
        help="Path to Claude's flat Excel workbook (defaults to data/SY_timetable_flat.xlsx).",
    )
    parser.add_argument(
        "--validate-only",
        action="store_true",
        help="Validate workbook structure and references without changing the database.",
    )
    args = parser.parse_args()

    try:
        import_workbook(args.excel, validate_only=args.validate_only)
    except Exception as exc:
        print(f"\nSETUP FAILED: {exc}")
        print("No partial import was committed. Fix the workbook/configuration and try again.")
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
