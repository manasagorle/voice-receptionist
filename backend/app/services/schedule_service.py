"""
Schedule service: finding open slots. Pure business logic, no HTTP/FastAPI
concerns -- this is what api/appointment.py calls, and what a future
non-HTTP caller (a script, another service) could call too.
"""

from __future__ import annotations

from datetime import datetime, time as dtime
from zoneinfo import ZoneInfo

from sqlalchemy import and_
from sqlalchemy.orm import Session

from app.database.models import Department, Doctor, Slot

IST = ZoneInfo("Asia/Kolkata")  # Sakra World Hospital is in Bangalore, India

TIME_OF_DAY_RANGES = {
    "morning": (dtime(0, 0), dtime(12, 0)),
    "afternoon": (dtime(12, 0), dtime(17, 0)),
    "evening": (dtime(17, 0), dtime(23, 59)),
}

MAX_RESULTS = 5  # keep voice responses short -- never read out more than this


class InvalidSearchError(ValueError):
    """Raised when neither department nor doctor_name is given, or date is malformed."""


def find_open_slots(
    db: Session,
    *,
    department: str | None = None,
    doctor_name: str | None = None,
    date_str: str | None = None,
    time_of_day: str | None = None,
) -> list[dict]:
    """
    Returns up to MAX_RESULTS open slots matching the given filters, as plain
    dicts ready to serialize. Raises InvalidSearchError on bad input.
    """
    if not department and not doctor_name:
        raise InvalidSearchError("Provide either department or doctor_name")

    q = (
        db.query(Slot, Doctor, Department)
        .join(Doctor, Slot.doctor_id == Doctor.id)
        .join(Department, Doctor.department_id == Department.id)
        .filter(Slot.status == "open")
    )

    if doctor_name:
        q = q.filter(Doctor.name.ilike(f"%{doctor_name}%"))
    elif department:
        q = q.filter(Department.name.ilike(f"%{department}%"))

    if date_str:
        try:
            target_date = datetime.strptime(date_str, "%Y-%m-%d").date()
        except ValueError as e:
            raise InvalidSearchError("date must be YYYY-MM-DD") from e
        start = datetime.combine(target_date, dtime.min, tzinfo=IST)
        end = datetime.combine(target_date, dtime.max, tzinfo=IST)
        q = q.filter(and_(Slot.start_time >= start, Slot.start_time <= end))
    else:
        # default search window: now -> next 14 days (IST-aware to match stored slots)
        q = q.filter(Slot.start_time >= datetime.now(IST))

    q = q.order_by(Slot.start_time.asc())
    rows = q.limit(60).all()  # overfetch, then filter time_of_day + cap below

    results: list[dict] = []
    for slot, doc, dept in rows:
        if time_of_day and time_of_day.lower() in TIME_OF_DAY_RANGES:
            lo, hi = TIME_OF_DAY_RANGES[time_of_day.lower()]
            t = slot.start_time.astimezone(IST).time()
            if not (lo <= t <= hi):
                continue
        results.append(
            {
                "slot_id": slot.id,
                "doctor_id": doc.id,
                "doctor_name": doc.name,
                "doctor_title": doc.title,
                "department": dept.name,
                "start_time": slot.start_time.astimezone(IST).isoformat(),
                "end_time": slot.end_time.astimezone(IST).isoformat(),
            }
        )
        if len(results) >= MAX_RESULTS:
            break

    return results


def doctor_name_for(db: Session, doctor_id: int) -> str:
    doc = db.query(Doctor).filter(Doctor.id == doctor_id).first()
    return doc.name if doc else ""