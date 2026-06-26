"""
HTTP layer for appointment search/booking/reschedule/cancel/lookup. These are
the exact endpoints the voice agent calls as tools (see backend/app/prompts
and the tool schemas referenced by agent/tools.json).

Kept intentionally thin: parse the request, call a service function, and
translate domain exceptions into HTTP status codes. All actual business
logic (slot search, locking, state transitions) lives in app/services/.
"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.appointment import (
    BookAppointmentRequest,
    CancelRequest,
    FindSlotsRequest,
    LookupRequest,
    RescheduleRequest,
)
from app.services import booking_service, conflict_service
from app.services.schedule_service import InvalidSearchError, find_open_slots

router = APIRouter()


@router.post("/find_slots")
def find_slots(req: FindSlotsRequest, db: Session = Depends(get_db)):
    try:
        results = find_open_slots(
            db,
            department=req.department,
            doctor_name=req.doctor_name,
            date_str=req.date,
            time_of_day=req.time_of_day,
        )
    except InvalidSearchError as e:
        raise HTTPException(400, str(e)) from e

    if not results:
        return {"found": False, "message": "No open slots matched. Try a different day, time of day, or doctor."}
    return {"found": True, "slots": results}


@router.post("/book_appointment")
def book_appointment(req: BookAppointmentRequest, db: Session = Depends(get_db)):
    try:
        return booking_service.book(
            db,
            slot_id=req.slot_id,
            patient_name=req.patient_name,
            patient_phone=req.patient_phone,
            reason=req.reason,
        )
    except conflict_service.SlotNotFoundError as e:
        raise HTTPException(404, "Slot not found") from e
    except conflict_service.SlotUnavailableError as e:
        raise HTTPException(409, "This slot is no longer available. Please choose another.") from e


@router.post("/reschedule_appointment")
def reschedule_appointment(req: RescheduleRequest, db: Session = Depends(get_db)):
    try:
        return booking_service.reschedule(db, confirmation_code=req.confirmation_code, new_slot_id=req.new_slot_id)
    except booking_service.AppointmentNotFoundError as e:
        raise HTTPException(404, "No active appointment found with that confirmation code.") from e
    except conflict_service.SlotNotFoundError as e:
        raise HTTPException(404, "New slot not found") from e
    except conflict_service.SlotUnavailableError as e:
        raise HTTPException(409, "That new slot is no longer available. Please choose another.") from e
    except booking_service.DifferentDoctorError as e:
        raise HTTPException(400, "New slot must be with the same doctor. Book a fresh appointment to switch doctors.") from e


@router.post("/cancel_appointment")
def cancel_appointment(req: CancelRequest, db: Session = Depends(get_db)):
    try:
        return booking_service.cancel(db, confirmation_code=req.confirmation_code)
    except booking_service.AppointmentNotFoundError as e:
        raise HTTPException(404, "No active appointment found with that confirmation code.") from e


@router.post("/lookup_appointment")
def lookup_appointment(req: LookupRequest, db: Session = Depends(get_db)):
    try:
        return booking_service.lookup(db, confirmation_code=req.confirmation_code, patient_phone=req.patient_phone)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e