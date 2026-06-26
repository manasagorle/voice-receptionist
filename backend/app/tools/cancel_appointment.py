"""
Tool: cancel_appointment

{
  "name": "cancel_appointment",
  "description": "Cancels an existing confirmed appointment. Confirm the
    doctor and time with the caller before calling this.",
  "parameters": {
    "type": "object",
    "properties": {"confirmation_code": {"type": "string"}},
    "required": ["confirmation_code"]
  }
}
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.services import booking_service


def cancel_appointment(db: Session, *, confirmation_code: str) -> dict:
    try:
        return booking_service.cancel(db, confirmation_code=confirmation_code)
    except booking_service.AppointmentNotFoundError:
        return {"success": False, "error": "appointment_not_found"}
    