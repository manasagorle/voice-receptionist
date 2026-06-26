"""
Receives Vapi server-side webhook events (call-start, call-end, status
updates) and persists end-of-call transcripts + tool-call traces into
call_logs. This is what lets the eval harness's conversational layer
independently verify what the agent actually did, not just what it claimed.

Vapi webhook docs: https://docs.vapi.ai/server-url
"""

import json

from fastapi import APIRouter, Request

from app.database import SessionLocal
from app.database.models import CallLog

router = APIRouter()


@router.post("/vapi/webhook")
async def vapi_webhook(request: Request):
    payload = await request.json()
    message = payload.get("message", payload)
    msg_type = message.get("type")

    db = SessionLocal()
    try:
        call = message.get("call", {})
        call_id = call.get("id")
        if not call_id:
            return {"received": True}

        log = db.query(CallLog).filter(CallLog.vapi_call_id == call_id).first()
        if not log:
            log = CallLog(
                vapi_call_id=call_id,
                caller_phone=(call.get("customer") or {}).get("number"),
            )
            db.add(log)
            db.flush()

        if msg_type == "end-of-call-report":
            transcript = message.get("transcript") or message.get("artifact", {}).get("transcript")
            tool_calls = message.get("artifact", {}).get("messages", [])
            log.transcript = json.dumps(transcript)
            log.tool_calls = json.dumps(tool_calls)
        db.commit()
    finally:
        db.close()

    return {"received": True}