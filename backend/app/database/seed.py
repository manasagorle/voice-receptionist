"""
Seed script for the Sakra World Hospital voice receptionist demo.

Loads REAL doctor/department data (data/clinic_doctors.json, produced by
scraper/scrape_doctors.py + scraper/map_departments.py from
https://www.sakraworldhospital.com/doctors) and generates a
SYNTHETIC-BUT-REALISTIC slot calendar for the next 14 days.

WHY SLOTS ARE SYNTHETIC: Sakra's live booking system
(patient.sakraworldhospital.com) is a third-party JS single-page app backed by
a private API we don't have access to, and it would be inappropriate to
reverse-engineer a real hospital's live booking/write endpoints for a demo
project. Instead we model realistic OPD (outpatient department) scheduling
conventions:
  - Senior/Director-level consultants: shorter OPD windows, longer
    per-patient slots (more time per patient).
  - Associate/junior consultants: longer OPD windows, shorter slots, higher
    throughput.
  - Standard Indian hospital OPD pattern: morning block (~9:30-13:00), some
    doctors also hold an evening block (~17:00-19:00).
  - Not every doctor is in every day -- working_days varies realistically.
  - ~28% of generated slots are pre-marked booked/blocked, to simulate a
    realistic partially-full calendar (so the agent has to handle "that
    slot's full" out of the box, not just in an empty-calendar demo).

Doctor identities, designations, and department mappings are real and
sourced; only the slot calendar is synthetic.

Run from backend/, with DATABASE_URL set (via .env or exported):
    python -m app.database.seed
"""

from __future__ import annotations

import json
import random
from datetime import datetime, time as dtime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from app.database import Base, SessionLocal, engine
from app.database.models import Appointment, Department, Doctor, Patient, Slot

random.seed(42)  # reproducible demo data

IST = ZoneInfo("Asia/Kolkata")  # Sakra World Hospital is in Bangalore, India

# seed.py lives at backend/app/database/seed.py, so data/ is 3 levels up
DATA_PATH = Path(__file__).resolve().parent.parent.parent.parent / "data" / "clinic_doctors.json"

DAYS_AHEAD = 14
PRE_BOOKED_FRACTION = 0.28  # fraction of generated slots marked already booked

DEFAULT_SCHEDULE = {
    "consult_duration_minutes": 15,
    "working_days": [0, 1, 2, 3, 4, 5],  # Mon-Sat
    "opd_start": dtime(9, 30),
    "opd_end": dtime(13, 0),
}


def load_clinic_data() -> dict:
    with open(DATA_PATH) as f:
        return json.load(f)


def parse_schedule_override(raw: dict | None) -> dict:
    """Converts JSON-friendly schedule override fields (strings for times)
    into the python objects build_slots_for_doctor expects."""
    if not raw:
        return {}
    out = dict(raw)
    for key in ("opd_start", "opd_end", "opd_start_evening", "opd_end_evening"):
        if key in out and out[key] is not None:
            h, m = map(int, out[key].split(":"))
            out[key] = dtime(h, m)
    return out


def get_or_create_department(db, name: str) -> Department:
    dept = db.query(Department).filter_by(name=name).first()
    if not dept:
        dept = Department(name=name)
        db.add(dept)
        db.flush()
    return dept


def build_slots_for_doctor(schedule: dict) -> list[tuple[datetime, datetime]]:
    """Generates (start, end) datetime tuples for the next DAYS_AHEAD days,
    as Asia/Kolkata-aware datetimes (so they store/read back correctly
    regardless of the DB session's timezone setting)."""
    today = datetime.now(IST).date()
    slots: list[tuple[datetime, datetime]] = []

    for offset in range(DAYS_AHEAD):
        day = today + timedelta(days=offset)
        if day.weekday() not in schedule["working_days"]:
            continue

        blocks = [(schedule["opd_start"], schedule["opd_end"])]
        if schedule.get("opd_start_evening") and schedule.get("opd_end_evening"):
            blocks.append((schedule["opd_start_evening"], schedule["opd_end_evening"]))

        for start_t, end_t in blocks:
            cur = datetime.combine(day, start_t, tzinfo=IST)
            end_dt = datetime.combine(day, end_t, tzinfo=IST)
            step = timedelta(minutes=schedule["consult_duration_minutes"])
            while cur + step <= end_dt:
                slots.append((cur, cur + step))
                cur += step

    return slots


def seed() -> None:
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        # Wipe existing demo data for idempotent re-seeding (safe: demo DB only)
        db.query(Appointment).delete()
        db.query(Slot).delete()
        db.query(Patient).delete()
        db.query(Doctor).delete()
        db.query(Department).delete()
        db.commit()

        clinic = load_clinic_data()

        dept_cache = {name: get_or_create_department(db, name) for name in clinic["departments_supported"]}
        db.commit()

        doctor_schedules: list[tuple[Doctor, dict]] = []
        for doc in clinic["doctors"]:
            schedule = {**DEFAULT_SCHEDULE, **parse_schedule_override(doc.get("schedule_override"))}
            dept = dept_cache[doc["department"]]
            d = Doctor(
                name=doc["name"],
                title=doc["title"],
                department_id=dept.id,
                sub_specialty=doc.get("sub_specialty"),
                source_profile_url=doc.get("source_profile"),
                consult_duration_minutes=schedule["consult_duration_minutes"],
                working_days=schedule["working_days"],
                opd_start=schedule["opd_start"],
                opd_end=schedule["opd_end"],
                opd_start_evening=schedule.get("opd_start_evening"),
                opd_end_evening=schedule.get("opd_end_evening"),
            )
            db.add(d)
            db.flush()
            doctor_schedules.append((d, schedule))
        db.commit()

        total_slots = 0
        total_pre_booked = 0

        for d, schedule in doctor_schedules:
            for start, end in build_slots_for_doctor(schedule):
                status = "booked" if random.random() < PRE_BOOKED_FRACTION else "open"
                if status == "booked":
                    total_pre_booked += 1
                db.add(Slot(doctor_id=d.id, start_time=start, end_time=end, status=status))
                total_slots += 1
        db.commit()

        # Backfill demo patient + appointment rows for slots marked "booked",
        # so the appointments table stays consistent (useful for sanity checks).
        booked_slots = db.query(Slot).filter(Slot.status == "booked").all()
        for i, slot in enumerate(booked_slots):
            patient = Patient(name=f"Demo Patient {i + 1}", phone=f"+9180000{i:05d}")
            db.add(patient)
            db.flush()
            db.add(
                Appointment(
                    patient_id=patient.id,
                    doctor_id=slot.doctor_id,
                    slot_id=slot.id,
                    status="confirmed",
                    reason="Pre-seeded demo appointment",
                    confirmation_code=f"SKR{1000 + i}",
                )
            )
        db.commit()

        print(f"Seeded {len(doctor_schedules)} doctors across {len(dept_cache)} departments.")
        print(f"Generated {total_slots} slots over the next {DAYS_AHEAD} days.")
        print(
            f"Pre-booked {total_pre_booked} slots "
            f"({total_pre_booked / total_slots:.0%}) to simulate a partially-full real calendar."
        )
    finally:
        db.close()


if __name__ == "__main__":
    seed()