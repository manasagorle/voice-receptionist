"""
Booking service: book / reschedule / cancel / lookup appointments.
Composes conflict_service (for atomic slot claiming) and is the only place
that creates/mutates Appointment rows.
"""

from __future__ import annotations

import random
import string
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.database.models import Appointment, Doctor, Patient, Slot
from app.services import conflict_service
from app.services.schedule_service import doctor_name_for

IST = ZoneInfo("Asia/Kolkata")


class AppointmentNotFoundError(Exception):
    pass


class DifferentDoctorError(Exception):
    """Raised when a reschedule target slot belongs to a different doctor
    than the original appointment -- rescheduling can only move within the
    same doctor's calendar; switching doctors is a fresh booking."""


def _gen_confirmation_code(db: Session) -> str:
    """
    Generates a confirmation code, retrying on collision. A collision must
    never surface as a raw 500, since confirmation_code is a unique column.
    """
    for _ in range(20):
        code = "SKR" + "".join(random.choices(string.digits, k=4))
        if not db.query(Appointment).filter(Appointment.confirmation_code == code).first():
            return code
    return "SKR" + "".join(random.choices(string.digits, k=6))  # wider fallback space


def book(db: Session, *, slot_id: int, patient_name: str, patient_phone: str, reason: str | None) -> dict:
    """Atomically claims a slot and creates a confirmed appointment."""
    slot = conflict_service.claim_slot(db, slot_id)  # raises SlotNotFoundError / SlotUnavailableError

    patient = Patient(name=patient_name, phone=patient_phone)
    db.add(patient)
    db.flush()

    code = _gen_confirmation_code(db)
    appt = Appointment(
        patient_id=patient.id,
        doctor_id=slot.doctor_id,
        slot_id=slot.id,
        status="confirmed",
        reason=reason,
        confirmation_code=code,
    )
    db.add(appt)
    db.commit()

    return {
        "success": True,
        "confirmation_code": code,
        "doctor_name": doctor_name_for(db, slot.doctor_id),
        "start_time": slot.start_time.astimezone(IST).isoformat(),
    }


def reschedule(db: Session, *, confirmation_code: str, new_slot_id: int) -> dict:
    """
    Moves an existing confirmed appointment to a new slot with the SAME
    doctor. The old confirmation code is retired (status -> 'rescheduled')
    and a new one issued, so a stale old code can never be reused.
    """
    appt = (
        db.query(Appointment)
        .filter(Appointment.confirmation_code == confirmation_code, Appointment.status == "confirmed")
        .first()
    )
    if not appt:
        raise AppointmentNotFoundError(f"No active appointment found for code {confirmation_code!r}")

    new_slot = db.query(Slot).filter(Slot.id == new_slot_id).with_for_update().first()
    if not new_slot:
        raise conflict_service.SlotNotFoundError(f"Slot {new_slot_id} not found")
    if new_slot.status != "open":
        raise conflict_service.SlotUnavailableError(f"Slot {new_slot_id} is not open")
    if new_slot.doctor_id != appt.doctor_id:
        raise DifferentDoctorError("New slot must be with the same doctor")

    conflict_service.release_slot(db, appt.slot_id)
    new_slot.status = "booked"
    appt.status = "rescheduled"
    appt.updated_at = datetime.now()

    new_code = _gen_confirmation_code(db)
    new_appt = Appointment(
        patient_id=appt.patient_id,
        doctor_id=appt.doctor_id,
        slot_id=new_slot.id,
        status="confirmed",
        reason=appt.reason,
        confirmation_code=new_code,
        rescheduled_from_appointment_id=appt.id,
    )
    db.add(new_appt)
    db.commit()

    return {
        "success": True,
        "new_confirmation_code": new_code,
        "doctor_name": doctor_name_for(db, new_slot.doctor_id),
        "new_start_time": new_slot.start_time.astimezone(IST).isoformat(),
    }


def cancel(db: Session, *, confirmation_code: str) -> dict:
    appt = (
        db.query(Appointment)
        .filter(Appointment.confirmation_code == confirmation_code, Appointment.status == "confirmed")
        .first()
    )
    if not appt:
        raise AppointmentNotFoundError(f"No active appointment found for code {confirmation_code!r}")

    conflict_service.release_slot(db, appt.slot_id)
    appt.status = "cancelled"
    appt.cancelled_at = datetime.now()
    db.commit()
    return {"success": True, "message": "Appointment cancelled."}


def lookup(db: Session, *, confirmation_code: str | None = None, patient_phone: str | None = None) -> dict:
    if not confirmation_code and not patient_phone:
        raise ValueError("Provide confirmation_code or patient_phone")

    q = (
        db.query(Appointment, Slot, Doctor)
        .join(Slot, Appointment.slot_id == Slot.id)
        .join(Doctor, Appointment.doctor_id == Doctor.id)
        .filter(Appointment.status == "confirmed")
    )
    if confirmation_code:
        q = q.filter(Appointment.confirmation_code == confirmation_code)
    else:
        q = q.join(Patient, Appointment.patient_id == Patient.id).filter(Patient.phone == patient_phone)

    rows = q.order_by(Slot.start_time.asc()).all()
    if not rows:
        return {"found": False}

    return {
        "found": True,
        "appointments": [
            {
                "confirmation_code": appt.confirmation_code,
                "doctor_name": doc.name,
                "department_id": doc.department_id,
                "start_time": slot.start_time.astimezone(IST).isoformat(),
                "reason": appt.reason,
            }
            for appt, slot, doc in rows
        ],
    }