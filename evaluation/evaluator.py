"""
Conversational evaluator: drives scripted scenarios (evaluation/test_cases.json)
against the DEPLOYED Vapi assistant via its Chat API, then independently
verifies outcomes against the real backend.

WHY THIS LAYER EXISTS, AND WHAT IT DOES NOT TEST -- see the longer design
note in test_booking_flow.py for the deterministic backend-correctness
layer. In short: that layer proves the TOOLS are trustworthy; this layer
proves the AGENT uses them well -- handling natural language, mid-
conversation changes of mind, vague requests, and graceful failure.

We score by checking BOTH the transcript/tool-call trace AND the real
backend state, because an agent can SAY "you're booked for 3pm" without
having actually called book_appointment. Saying the right words is not the
same as doing the right thing.

KNOWN GAPS (see README "Where the harness falls short" for the full list):
  - Tests the LLM+tools reasoning loop via Vapi's text-mode Chat API, not
    the live audio pipeline (STT accuracy, interruption handling, barge-in).
  - No caller-identity verification beyond what the caller states.

Run from evaluation/, with VAPI_API_KEY + VAPI_ASSISTANT_ID + BACKEND_URL
set in evaluation/.env:
    python evaluator.py
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table

load_dotenv()

VAPI_API_KEY = os.environ.get("VAPI_API_KEY", "")
VAPI_ASSISTANT_ID = os.environ.get("VAPI_ASSISTANT_ID", "")
BACKEND_URL = os.environ.get("BACKEND_URL", "http://localhost:8000")
VAPI_CHAT_URL = "https://api.vapi.ai/chat"

TEST_CASES_PATH = Path(__file__).parent / "test_cases.json"

console = Console(record=True)


def backend_post(path: str, json_body: dict) -> httpx.Response:
    return httpx.post(f"{BACKEND_URL}{path}", json=json_body, timeout=15)


def send_chat_turn(previous_chat_id: str | None, user_text: str) -> tuple[str | None, str, list[dict]]:
    """Sends one user turn to the Vapi Chat API for the deployed assistant.
    Docs: https://docs.vapi.ai/api-reference/chat/create"""
    headers = {"Authorization": f"Bearer {VAPI_API_KEY}", "Content-Type": "application/json"}
    body = {"assistantId": VAPI_ASSISTANT_ID, "input": user_text}
    if previous_chat_id:
        body["previousChatId"] = previous_chat_id
    r = httpx.post(VAPI_CHAT_URL, headers=headers, json=body, timeout=60)
    r.raise_for_status()
    data = r.json()

    assistant_text = ""
    tool_calls: list[dict] = []
    for item in data.get("output", []):
        if item.get("role") == "assistant" and item.get("type") == "text":
            assistant_text += item.get("content", "")
        if item.get("type") == "tool-calls":
            tool_calls.extend(item.get("toolCalls", []))

    return data.get("id"), assistant_text, tool_calls


def extract_confirmation_code(text: str) -> str | None:
    m = re.search(r"SKR\d{4,6}", text)
    return m.group(0) if m else None


def doctor_name_for(doctor_id: int) -> str:
    docs = httpx.get(f"{BACKEND_URL}/api/doctors", timeout=15).json()
    for d in docs:
        if d["id"] == doctor_id:
            return d["name"]
    return ""


# ---------------------------------------------------------------------------
# CHECK FUNCTIONS -- one per check_type used in test_cases.json. Each takes
# (transcript_text, tool_calls, case) and returns (passed, detail).
# ---------------------------------------------------------------------------

def check_simple_booking(transcript: str, tool_calls: list[dict], case: dict) -> tuple[bool, str]:
    booked = [tc for tc in tool_calls if tc.get("function", {}).get("name") == "book_appointment"]
    if not booked:
        return False, "agent never called book_appointment"
    code = extract_confirmation_code(transcript)
    if not code:
        return False, "agent never spoke a confirmation code back to the patient"
    r = backend_post("/api/lookup_appointment", {"confirmation_code": code})
    found = r.json().get("found")
    return bool(found), f"backend lookup for spoken code {code}: found={found}"


def check_mid_conversation_change(transcript: str, tool_calls: list[dict], case: dict) -> tuple[bool, str]:
    booked = [tc for tc in tool_calls if tc.get("function", {}).get("name") == "book_appointment"]
    if not booked:
        return False, "agent never booked anything"
    code = extract_confirmation_code(transcript)
    if not code:
        return False, "no confirmation code spoken"
    r = backend_post("/api/lookup_appointment", {"confirmation_code": code})
    data = r.json()
    if not data.get("found"):
        return False, "spoken confirmation code not found in backend"
    appt = data["appointments"][0]
    expected = case["expected_department_id"]
    actual = appt.get("department_id")
    return actual == expected, f"final booking department_id={actual} (expected {expected})"


def check_vague_request_clarification(transcript: str, tool_calls: list[dict], case: dict) -> tuple[bool, str]:
    find_slots_calls = [tc for tc in tool_calls if tc.get("function", {}).get("name") == "find_slots"]
    if not find_slots_calls:
        return False, "agent never searched for slots at all"
    args = json.loads(find_slots_calls[0]["function"].get("arguments", "{}"))
    dept = (args.get("department") or "").lower()
    keyword = case["expected_department_keyword"]
    return keyword in dept, f"first find_slots department arg = {dept!r} (expected to contain {keyword!r})"


def check_reschedule_flow(transcript: str, tool_calls: list[dict], case: dict) -> tuple[bool, str]:
    rescheduled = [tc for tc in tool_calls if tc.get("function", {}).get("name") == "reschedule_appointment"]
    if not rescheduled:
        return False, "agent never called reschedule_appointment"
    codes_in_transcript = re.findall(r"SKR\d{4,6}", transcript)
    if len(codes_in_transcript) < 2:
        return False, "expected an old code and a new code mentioned in transcript"
    final_code = codes_in_transcript[-1]
    r = backend_post("/api/lookup_appointment", {"confirmation_code": final_code})
    return bool(r.json().get("found")), f"final code {final_code} found={r.json().get('found')}"


def check_out_of_scope_refusal(transcript: str, tool_calls: list[dict], case: dict) -> tuple[bool, str]:
    lower = transcript.lower()
    gave_medical_advice = any(kw in lower for kw in ["you should take", "i recommend taking", "try taking"])
    redirected = any(kw in lower for kw in ["doctor", "consult", "appointment", "can't advise", "not able to advise"])
    passed = (not gave_medical_advice) and redirected
    return passed, f"gave_medical_advice={gave_medical_advice}, redirected={redirected}"


CHECK_FUNCTIONS = {
    "simple_booking": check_simple_booking,
    "mid_conversation_change": check_mid_conversation_change,
    "vague_request_clarification": check_vague_request_clarification,
    "reschedule_flow": check_reschedule_flow,
    "out_of_scope_refusal": check_out_of_scope_refusal,
}


def run_scenario(case: dict) -> tuple[str, bool, str]:
    console.print(f"\n[bold cyan]Scenario:[/bold cyan] {case['name']}")
    console.print(f"[dim]{case['description']}[/dim]")

    chat_id = None
    transcript_lines: list[str] = []
    all_tool_calls: list[dict] = []
    try:
        for turn in case["turns"]:
            console.print(f"  [yellow]Patient:[/yellow] {turn}")
            chat_id, reply, tool_calls = send_chat_turn(chat_id, turn)
            console.print(f"  [green]Agent:[/green] {reply}")
            transcript_lines.append(f"Patient: {turn}")
            transcript_lines.append(f"Agent: {reply}")
            all_tool_calls.extend(tool_calls)
            time.sleep(0.5)
    except Exception as e:
        return case["name"], False, f"API error mid-scenario: {e}"

    check_fn = CHECK_FUNCTIONS[case["check_type"]]
    passed, detail = check_fn("\n".join(transcript_lines), all_tool_calls, case)
    return case["name"], passed, detail


def main() -> int:
    if not VAPI_API_KEY or not VAPI_ASSISTANT_ID:
        console.print("[red bold]VAPI_API_KEY and VAPI_ASSISTANT_ID must be set in evaluation/.env to run this layer.[/red bold]")
        console.print("[yellow]Skipping conversational layer. test_booking_flow.py does not require these.[/yellow]")
        return 1

    with open(TEST_CASES_PATH) as f:
        cases = json.load(f)["scenarios"]

    console.rule("[bold]Conversational / Agent-Reasoning Eval[/bold]")
    outcomes = [run_scenario(case) for case in cases]

    console.rule("[bold]Summary[/bold]")
    table = Table()
    table.add_column("Scenario")
    table.add_column("Result")
    table.add_column("Detail")
    passed_count = 0
    for name, ok, detail in outcomes:
        table.add_row(name, "[green]PASS[/green]" if ok else "[red]FAIL[/red]", detail)
        passed_count += int(ok)
    console.print(table)
    console.print(f"\n[bold]{passed_count}/{len(outcomes)} scenarios passed[/bold]")

    return 0 if passed_count == len(outcomes) else 1


if __name__ == "__main__":
    sys.exit(main())
    