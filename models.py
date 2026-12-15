"""Small, normalized schema for the first timetable-agent version."""
from __future__ import annotations

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from db import Base


class Faculty(Base):
    __tablename__ = "faculty"

    # Stable internal ID; abbr is the external key present in the workbook.
    # setup_db.py preserves IDs by abbreviation when the workbook is re-imported.
    id: Mapped[str] = mapped_column(String(20), primary_key=True)
    abbr: Mapped[str] = mapped_column(String(20), nullable=False, unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False)
    verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class Room(Base):
    __tablename__ = "rooms"

    code: Mapped[str] = mapped_column(String(30), primary_key=True)
    kind: Mapped[str] = mapped_column(String(50), nullable=False, default="UNKNOWN")


class TimetableEntry(Base):
    __tablename__ = "timetable_entries"
    __table_args__ = (
        CheckConstraint("start_period >= 1", name="ck_timetable_start_period_positive"),
        CheckConstraint("end_period >= start_period", name="ck_timetable_period_range"),
        Index("ix_timetable_division_day", "division", "day"),
        Index("ix_timetable_faculty_day", "faculty_id", "day"),
        Index("ix_timetable_room_day", "room_code", "day"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    division: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    day: Mapped[str] = mapped_column(String(3), nullable=False, index=True)
    start_period: Mapped[int] = mapped_column(Integer, nullable=False)
    end_period: Mapped[int] = mapped_column(Integer, nullable=False)
    activity_type: Mapped[str] = mapped_column(String(40), nullable=False)
    subject: Mapped[str] = mapped_column(String(200), nullable=False)
    faculty_id: Mapped[str | None] = mapped_column(
        String(20), ForeignKey("faculty.id", ondelete="SET NULL"), nullable=True, index=True
    )
    room_code: Mapped[str | None] = mapped_column(
        String(30), ForeignKey("rooms.code", ondelete="SET NULL"), nullable=True
    )
    batch: Mapped[str | None] = mapped_column(String(40), nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
