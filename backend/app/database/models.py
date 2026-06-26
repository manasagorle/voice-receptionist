"""
SQLAlchemy 2.0-style ORM models, using the typed `Mapped[...]` / `mapped_column`
declarative style rather than the legacy `Column(...)` style. This gives real
type checking in VS Code/Pylance for every model attribute.
"""

from __future__ import annotations

import datetime as dt

from sqlalchemy import ARRAY, ForeignKey, Integer, Time
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.connection import Base


class Department(Base):
    __tablename__ = "departments"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(unique=True)

    doctors: Mapped[list["Doctor"]] = relationship(back_populates="department")


class Doctor(Base):
    __tablename__ = "doctors"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    title: Mapped[str]
    department_id: Mapped[int] = mapped_column(ForeignKey("departments.id"))
    sub_specialty: Mapped[str | None]
    source_profile_url: Mapped[str | None]
    consult_duration_minutes: Mapped[int] = mapped_column(default=15)
    working_days: Mapped[list[int]] = mapped_column(ARRAY(Integer))
    opd_start: Mapped[dt.time] = mapped_column(Time)
    opd_end: Mapped[dt.time] = mapped_column(Time)
    opd_start_evening: Mapped[dt.time | None] = mapped_column(Time)
    opd_end_evening: Mapped[dt.time | None] = mapped_column(Time)
    active: Mapped[bool] = mapped_column(default=True)

    department: Mapped[Department] = relationship(back_populates="doctors")


class Patient(Base):
    __tablename__ = "patients"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    phone: Mapped[str]
    created_at: Mapped[dt.datetime] = mapped_column(
        server_default="now()", insert_default=dt.datetime.now
    )


class Slot(Base):
    __tablename__ = "slots"

    id: Mapped[int] = mapped_column(primary_key=True)
    doctor_id: Mapped[int] = mapped_column(ForeignKey("doctors.id"))
    start_time: Mapped[dt.datetime] = mapped_column(index=True)
    end_time: Mapped[dt.datetime]
    status: Mapped[str] = mapped_column(default="open")  # open | held | booked | blocked


class Appointment(Base):
    __tablename__ = "appointments"

    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"))
    doctor_id: Mapped[int] = mapped_column(ForeignKey("doctors.id"))
    slot_id: Mapped[int] = mapped_column(ForeignKey("slots.id"))
    status: Mapped[str] = mapped_column(default="confirmed")  # confirmed | cancelled | rescheduled | completed
    reason: Mapped[str | None]
    confirmation_code: Mapped[str] = mapped_column(unique=True)
    created_at: Mapped[dt.datetime] = mapped_column(
        server_default="now()", insert_default=dt.datetime.now
    )
    updated_at: Mapped[dt.datetime] = mapped_column(
        server_default="now()", insert_default=dt.datetime.now
    )
    cancelled_at: Mapped[dt.datetime | None]
    rescheduled_from_appointment_id: Mapped[int | None] = mapped_column(
        ForeignKey("appointments.id")
    )


class CallLog(Base):
    """Populated via the Vapi end-of-call webhook. Feeds the eval harness's
    conversational layer, which cross-checks what the agent SAID against what
    actually happened in the appointments table."""

    __tablename__ = "call_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    vapi_call_id: Mapped[str | None] = mapped_column(unique=True)
    caller_phone: Mapped[str | None]
    started_at: Mapped[dt.datetime] = mapped_column(
        server_default="now()", insert_default=dt.datetime.now
    )
    ended_at: Mapped[dt.datetime | None]
    transcript: Mapped[str | None]  # stored as a JSON string for portability
    tool_calls: Mapped[str | None]
    outcome: Mapped[str | None]
    appointment_id: Mapped[int | None] = mapped_column(ForeignKey("appointments.id"))