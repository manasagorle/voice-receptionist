"""
Tool: reschedule_appointment

{
  "name": "reschedule_appointment",
  "description": "Moves an existing confirmed appointment to a new slot
    with the SAME doctor. Fails if new_slot_id belongs to a different
    doctor -- in that case, cancel and book fresh instead.",
  "parameters": {
    "type": "object",
    "properties": {
      "confirmation_code": {"type": "string"},
      "new_slot_id": {"type": "integer"}
    },
    "required": ["confirmation_code", "new_slot_id"]
  }
}
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.services import booking_service, conflict_service


def reschedule_appointment(db: Session, *, confirmation_code: str, new_slot_id: int) -> dict:
    try:
        return booking_service.reschedule(db, confirmation_code=confirmation_code, new_slot_id=new_slot_id)
    except booking_service.AppointmentNotFoundError:
        return {"success": False, "error": "appointment_not_found"}
    except conflict_service.SlotNotFoundError:
        return {"success": False, "error": "new_slot_not_found"}
    except conflict_service.SlotUnavailableError:
        return {"success": False, "error": "new_slot_unavailable"}
    except booking_service.DifferentDoctorError:
        return {"success": False, "error": "different_doctor"}
    