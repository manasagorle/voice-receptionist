"""
Tool: lookup_appointment

Used when a caller wants to reschedule/cancel but doesn't have their
confirmation code handy -- looks up by phone number instead.

{
  "name": "lookup_appointment",
  "description": "Finds an existing appointment by confirmation code OR by
    patient phone number.",
  "parameters": {
    "type": "object",
    "properties": {
      "confirmation_code": {"type": "string"},
      "patient_phone": {"type": "string"}
    }
  }
}
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.services import booking_service


def lookup_appointment(db: Session, *, confirmation_code: str | None = None, patient_phone: str | None = None) -> dict:
    try:
        return booking_service.lookup(db, confirmation_code=confirmation_code, patient_phone=patient_phone)
    except ValueError:
        return {"found": False, "error": "no_identifier_provided"}
    