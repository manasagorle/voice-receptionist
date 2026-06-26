"""
Tool: get_doctor_availability

This module is the direct Python-level equivalent of the find_slots HTTP
tool the voice agent calls (see backend/app/api/appointment.py for the HTTP
wrapper, and agent/tools.json for the JSON schema Vapi uses to invoke it).

Having this as a standalone, directly-importable function means:
  1. It can be unit tested without spinning up FastAPI/HTTP at all.
  2. If we ever swap voice platforms (Vapi -> Pipecat -> LiveKit), the tool
     layer the new platform's function-calling needs to wrap is already
     isolated here, not tangled into FastAPI route handlers.

JSON schema for the calling agent (kept here so the schema lives next to
the function it describes, not just in agent/tools.json):

{
  "name": "search_doctors",
  "description": "Search for available appointment slots by department or
    specific doctor, optionally filtered by date and time of day. Returns
    up to 5 open slots. Always call this before booking.",
  "parameters": {
    "type": "object",
    "properties": {
      "department": {"type": "string"},
      "doctor_name": {"type": "string"},
      "date": {"type": "string", "description": "YYYY-MM-DD"},
      "time_of_day": {"type": "string", "enum": ["morning", "afternoon", "evening"]}
    }
  }
}
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.services.schedule_service import InvalidSearchError, find_open_slots


def search_doctors(
    db: Session,
    *,
    department: str | None = None,
    doctor_name: str | None = None,
    date: str | None = None,
    time_of_day: str | None = None,
) -> dict:
    """Returns {"found": bool, "slots": [...]} or {"found": False, "message": ...}."""
    try:
        slots = find_open_slots(
            db, department=department, doctor_name=doctor_name, date_str=date, time_of_day=time_of_day
        )
    except InvalidSearchError as e:
        return {"found": False, "message": str(e)}

    if not slots:
        return {"found": False, "message": "No open slots matched. Try a different day, time of day, or doctor."}
    return {"found": True, "slots": slots}