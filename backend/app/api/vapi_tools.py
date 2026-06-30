"""
Vapi-compatible tool endpoints.

WHY THIS FILE EXISTS:
Vapi's custom-tool protocol requires a specific response envelope:
    {"results": [{"toolCallId": "...", "result": "single-line string"}]}
not a plain REST JSON body. Our existing /api/find_slots, /api/book_appointment,
etc. (in appointment.py) return normal REST JSON and are used directly by
test_booking_flow.py, the /docs explorer, and any future non-Vapi client --
we don't want to change their shape just to satisfy one specific platform's
calling convention.

So this file is a thin translation layer: it receives Vapi's request shape
(which wraps the actual arguments inside message.toolCalls[].function.arguments
as a JSON string), calls the SAME service-layer functions appointment.py
uses, and wraps the result back into Vapi's required envelope.

Docs: https://docs.vapi.ai/tools/custom-tools-troubleshooting
"""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.services import booking_service, conflict_service
from app.services.schedule_service import InvalidSearchError, find_open_slots

router = APIRouter()


def _vapi_response(tool_call_id: str, result: dict | str) -> dict:
    """Wraps a result into Vapi's required envelope. result must end up as
    a single-line string -- Vapi's docs explicitly warn that line breaks in
    the result string cause parsing errors, so we json.dumps with no indent
    rather than pretty-printing."""
    if not isinstance(result, str):
        result = json.dumps(result, separators=(",", ":"))
    return {"results": [{"toolCallId": tool_call_id, "result": result}]}


async def _extract_call(request: Request) -> tuple[str, dict]:
    """Vapi posts: {"message": {"toolCalls": [{"id": "...", "function": {"arguments": "{...json string...}"}}]}}
    Returns (tool_call_id, parsed_arguments)."""
    payload = await request.json()
    message = payload.get("message", payload)
    tool_calls = message.get("toolCalls") or message.get("toolCallList") or []
    if not tool_calls:
        call = message
        call_id = call.get("id", "unknown")
        args = call.get("arguments", {})
    else:
        call = tool_calls[0]
        call_id = call.get("id", "unknown")
        function = call.get("function", {})
        raw_args = function.get("arguments", "{}")
        args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
    return call_id, args


@router.post("/vapi-tools/find_slots")
async def vapi_find_slots(request: Request, db: Session = Depends(get_db)):
    call_id, args = await _extract_call(request)
    try:
        slots = find_open_slots(
            db,
            department=args.get("department"),
            doctor_name=args.get("doctor_name"),
            date_str=args.get("date"),
            time_of_day=args.get("time_of_day"),
        )
    except InvalidSearchError as e:
        return _vapi_response(call_id, {"found": False, "message": str(e)})

    if not slots:
        return _vapi_response(call_id, {"found": False, "message": "No open slots matched. Try a different day, time of day, or doctor."})
    return _vapi_response(call_id, {"found": True, "slots": slots})


@router.post("/vapi-tools/book_appointment")
async def vapi_book_appointment(request: Request, db: Session = Depends(get_db)):
    call_id, args = await _extract_call(request)
    try:
        result = booking_service.book(
            db,
            slot_id=args["slot_id"],
            patient_name=args["patient_name"],
            patient_phone=args["patient_phone"],
            reason=args.get("reason"),
        )
        return _vapi_response(call_id, result)
    except conflict_service.SlotNotFoundError:
        return _vapi_response(call_id, {"success": False, "error": "Slot not found."})
    except conflict_service.SlotUnavailableError:
        return _vapi_response(call_id, {"success": False, "error": "This slot is no longer available. Please choose another."})


@router.post("/vapi-tools/reschedule_appointment")
async def vapi_reschedule_appointment(request: Request, db: Session = Depends(get_db)):
    call_id, args = await _extract_call(request)
    try:
        result = booking_service.reschedule(
            db,
            confirmation_code=args["confirmation_code"],
            new_slot_id=args["new_slot_id"],
        )
        return _vapi_response(call_id, result)
    except booking_service.AppointmentNotFoundError:
        return _vapi_response(call_id, {"success": False, "error": "No active appointment found with that confirmation code."})
    except conflict_service.SlotNotFoundError:
        return _vapi_response(call_id, {"success": False, "error": "New slot not found."})
    except conflict_service.SlotUnavailableError:
        return _vapi_response(call_id, {"success": False, "error": "That new slot is no longer available."})
    except booking_service.DifferentDoctorError:
        return _vapi_response(call_id, {"success": False, "error": "New slot must be with the same doctor."})


@router.post("/vapi-tools/cancel_appointment")
async def vapi_cancel_appointment(request: Request, db: Session = Depends(get_db)):
    call_id, args = await _extract_call(request)
    try:
        result = booking_service.cancel(db, confirmation_code=args["confirmation_code"])
        return _vapi_response(call_id, result)
    except booking_service.AppointmentNotFoundError:
        return _vapi_response(call_id, {"success": False, "error": "No active appointment found with that confirmation code."})


@router.post("/vapi-tools/lookup_appointment")
async def vapi_lookup_appointment(request: Request, db: Session = Depends(get_db)):
    call_id, args = await _extract_call(request)
    try:
        result = booking_service.lookup(
            db,
            confirmation_code=args.get("confirmation_code"),
            patient_phone=args.get("patient_phone"),
        )
        return _vapi_response(call_id, result)
    except ValueError as e:
        return _vapi_response(call_id, {"found": False, "error": str(e)})