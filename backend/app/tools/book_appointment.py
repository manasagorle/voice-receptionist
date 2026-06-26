"""
Tool: book_appointment

Direct Python-level equivalent of the book_appointment HTTP tool. See
app/api/appointment.py for the HTTP wrapper and agent/tools.json for the
JSON schema Vapi uses.

{
  "name": "book_appointment",
  "description": "Books a specific slot for a patient. Call only after the
    caller has explicitly agreed to a specific slot returned by
    search_doctors, and you have their name and phone number.",
  "parameters": {
    "type": "object",
    "properties": {
      "slot_id": {"type": "integer"},
      "patient_name": {"type": "string"},
      "patient_phone": {"type": "string"},
      "reason": {"type": "string"}
    },
    "required": ["slot_id", "patient_name", "patient_phone"]
  }
}
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.services import booking_service, conflict_service


def book_appointment(
    db: Session, *, slot_id: int, patient_name: str, patient_phone: str, reason: str | None = None
) -> dict:
    """Returns the booking service's success dict, or an error dict the
    agent can read back to the caller -- never raises, since this is the
    boundary the LLM tool-calling layer talks to directly."""
    try:
        return booking_service.book(
            db, slot_id=slot_id, patient_name=patient_name, patient_phone=patient_phone, reason=reason
        )
    except conflict_service.SlotNotFoundError:
        return {"success": False, "error": "slot_not_found"}
    except conflict_service.SlotUnavailableError:
        return {"success": False, "error": "slot_unavailable"}