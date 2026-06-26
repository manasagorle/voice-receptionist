"""
Eval Harness — Part 1: Backend Tool-Layer Correctness

WHY THIS LAYER EXISTS:
A voice agent is only as reliable as the tools it calls. If the booking backend
can double-book a slot, let a reschedule jump to a different doctor, or resurrect
a cancelled appointment, no amount of prompt engineering on the agent side fixes
that -- the failure is structural, not conversational. So before testing whether
the AGENT reasons well, we test whether the GROUND TRUTH it's reasoning over is
actually correct. This layer is deterministic and fast (no LLM, no voice) so it
can run on every commit, not just before a demo.

These are the dimensions we test and why each one matters for a phone-booking system:
  1. Concurrency safety -- two patients can call in at literally the same second.
     A receptionist system that double-books under concurrent load is unusable
     in production regardless of how good the voice layer sounds.
  2. State machine correctness -- a rescheduled appointment's OLD confirmation
     code must die, a cancelled slot must reopen, a reschedule must not silently
     let you switch doctors. These are the rules a human receptionist enforces
     by common sense; a backend has to enforce them explicitly.
  3. Error-path cleanliness -- every failure mode must return a clean, short,
     speakable error (not a stack trace) because the agent will read these
     errors back to the patient verbatim in some cases.
  4. Timezone correctness -- a hospital in Bangalore quoting "10 AM" had better
     mean 10 AM IST, not UTC. This was an actual bug caught during development
     (see README "Known Limitations / Bugs Found During Testing").

Run: python test_booking_flow.py  (from evaluation/, with BACKEND_URL set in evaluation/.env)
"""
import os
import sys
import time
import concurrent.futures
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
from dotenv import load_dotenv
from rich.console import Console
from rich.table import Table

load_dotenv()

BACKEND_URL = os.environ.get("BACKEND_URL", "http://localhost:8000")
IST = ZoneInfo("Asia/Kolkata")
console = Console(record=True)

results = []  # (test_name, passed: bool, detail: str)


def record(name, passed, detail=""):
    results.append((name, passed, detail))
    icon = "[green]PASS[/green]" if passed else "[red]FAIL[/red]"
    console.print(f"{icon}  {name}" + (f"  -- {detail}" if detail and not passed else ""))


def get(path, **kw):
    return httpx.get(f"{BACKEND_URL}{path}", timeout=15, **kw)


def post(path, json):
    return httpx.post(f"{BACKEND_URL}{path}", json=json, timeout=15)


def find_open_slot(doctor_name=None, department=None):
    body = {}
    if doctor_name:
        body["doctor_name"] = doctor_name
    if department:
        body["department"] = department
    r = post("/api/find_slots", body)
    data = r.json()
    if not data.get("found"):
        return None
    return data["slots"][0]


def find_two_slots_same_doctor():
    """Need two distinct open slots for the same doctor to test reschedule."""
    r = post("/api/find_slots", {"doctor_name": "Adil Sadiq"})
    data = r.json()
    if not data.get("found") or len(data["slots"]) < 2:
        # try another doctor with more slots
        r = post("/api/find_slots", {"doctor_name": "Adarsh Babu"})
        data = r.json()
    return data.get("slots", [])[:2]


# ---------------------------------------------------------------------------
# TEST 1: Health check
# ---------------------------------------------------------------------------
def test_health():
    try:
        r = get("/health")
        record("Backend is reachable and healthy", r.status_code == 200, r.text)
    except Exception as e:
        record("Backend is reachable and healthy", False, str(e))
        console.print("[red bold]Backend unreachable -- aborting remaining tests.[/red bold]")
        sys.exit(1)


# ---------------------------------------------------------------------------
# TEST 2: Real data sanity -- departments/doctors are non-empty and look real
# ---------------------------------------------------------------------------
def test_real_data_present():
    depts = get("/api/departments").json()
    docs = get("/api/doctors").json()
    record("At least 5 real departments are loaded", len(depts) >= 5, f"got {len(depts)}")
    record("At least 10 real doctors are loaded", len(docs) >= 10, f"got {len(docs)}")
    has_titles = all(d.get("title") and "Dr." in d.get("name", "") or "Dr" in d.get("name", "") for d in docs[:5])
    record("Doctors have real names/titles (spot check)", has_titles)


# ---------------------------------------------------------------------------
# TEST 3: find_slots requires at least one filter
# ---------------------------------------------------------------------------
def test_find_slots_requires_filter():
    r = post("/api/find_slots", {})
    record("find_slots rejects empty query with 400", r.status_code == 400, f"got {r.status_code}")


# ---------------------------------------------------------------------------
# TEST 4: Booking happy path
# ---------------------------------------------------------------------------
def test_book_happy_path():
    slot = find_open_slot(department="Orthopaedics")
    if not slot:
        record("Book happy path", False, "no open Orthopaedics slot found to test with")
        return None
    r = post("/api/book_appointment", {
        "slot_id": slot["slot_id"],
        "patient_name": "Eval Test Patient",
        "patient_phone": "+919999999001",
        "reason": "knee pain"
    })
    ok = r.status_code == 200 and r.json().get("success")
    record("Book happy path returns confirmation code", ok, r.text if not ok else "")
    return r.json().get("confirmation_code") if ok else None


# ---------------------------------------------------------------------------
# TEST 5: Double-booking is structurally impossible under concurrency
# This is the single most important correctness test in this harness --
# a phone system WILL receive near-simultaneous requests for popular slots.
# ---------------------------------------------------------------------------
def test_concurrent_double_booking():
    slot = find_open_slot(department="Cardiology")
    if not slot:
        record("Concurrency: no double-booking under 15 simultaneous requests", False, "no open slot found")
        return
    slot_id = slot["slot_id"]

    def attempt(i):
        try:
            r = post("/api/book_appointment", {
                "slot_id": slot_id,
                "patient_name": f"Concurrent Patient {i}",
                "patient_phone": f"+9199999991{i:02d}",
                "reason": "race test"
            })
            return r.status_code
        except Exception:
            return -1

    with concurrent.futures.ThreadPoolExecutor(max_workers=15) as ex:
        codes = list(ex.map(attempt, range(15)))

    successes = codes.count(200)
    conflicts = codes.count(409)
    errors = [c for c in codes if c not in (200, 409)]
    record(
        "Concurrency: exactly one of 15 simultaneous bookings succeeds",
        successes == 1 and conflicts == 14 and not errors,
        f"successes={successes} conflicts={conflicts} other={errors}"
    )


# ---------------------------------------------------------------------------
# TEST 6: Reschedule -- same doctor only, old code dies, old slot reopens
# ---------------------------------------------------------------------------
def test_reschedule_rules():
    slots = find_two_slots_same_doctor()
    if len(slots) < 2:
        record("Reschedule rules", False, "could not find 2 open slots for same doctor")
        return

    slot_a, slot_b = slots[0], slots[1]
    r = post("/api/book_appointment", {
        "slot_id": slot_a["slot_id"], "patient_name": "Resched Test", "patient_phone": "+919999999002"
    })
    if r.status_code != 200:
        record("Reschedule rules", False, f"setup booking failed: {r.text}")
        return
    code = r.json()["confirmation_code"]

    # 6a: reschedule to a DIFFERENT doctor's slot must be rejected
    other = find_open_slot(department="Pulmonology")
    if other and other["doctor_id"] != slot_a["doctor_id"]:
        r2 = post("/api/reschedule_appointment", {"confirmation_code": code, "new_slot_id": other["slot_id"]})
        record("Reschedule to a different doctor is rejected", r2.status_code == 400, r2.text if r2.status_code != 400 else "")

    # 6b: legit reschedule to same doctor's other slot succeeds
    r3 = post("/api/reschedule_appointment", {"confirmation_code": code, "new_slot_id": slot_b["slot_id"]})
    ok3 = r3.status_code == 200 and r3.json().get("success")
    record("Reschedule to same doctor's other slot succeeds", ok3, r3.text if not ok3 else "")
    new_code = r3.json().get("new_confirmation_code") if ok3 else None

    # 6c: old confirmation code must now be dead
    r4 = post("/api/lookup_appointment", {"confirmation_code": code})
    record("Old confirmation code is dead after reschedule", r4.json().get("found") is False, r4.text)

    # 6d: old slot must have reopened
    r5 = post("/api/find_slots", {"doctor_name": "placeholder"})  # not used, just structural
    slot_check = httpx.post(f"{BACKEND_URL}/api/find_slots", json={"doctor_name": _doctor_name_for(slot_a["doctor_id"])}, timeout=15)
    reopened = any(s["slot_id"] == slot_a["slot_id"] for s in slot_check.json().get("slots", []))
    record("Old slot reopens after reschedule", reopened)

    return new_code


def _doctor_name_for(doctor_id):
    docs = get("/api/doctors").json()
    for d in docs:
        if d["id"] == doctor_id:
            return d["name"]
    return ""


# ---------------------------------------------------------------------------
# TEST 7: Cancel -- slot reopens, code dies, double-cancel fails cleanly
# ---------------------------------------------------------------------------
def test_cancel_rules():
    slot = find_open_slot(department="Dentistry")
    if not slot:
        record("Cancel rules", False, "no open Dentistry slot found")
        return
    r = post("/api/book_appointment", {
        "slot_id": slot["slot_id"], "patient_name": "Cancel Test", "patient_phone": "+919999999003"
    })
    code = r.json().get("confirmation_code")

    r2 = post("/api/cancel_appointment", {"confirmation_code": code})
    record("Cancel succeeds", r2.status_code == 200 and r2.json().get("success"), r2.text)

    r3 = post("/api/find_slots", {"doctor_name": _doctor_name_for(slot["doctor_id"])})
    reopened = any(s["slot_id"] == slot["slot_id"] for s in r3.json().get("slots", []))
    record("Slot reopens after cancel", reopened)

    r4 = post("/api/cancel_appointment", {"confirmation_code": code})
    record("Double-cancel fails cleanly with 404 (not a crash)", r4.status_code == 404, f"got {r4.status_code}")


# ---------------------------------------------------------------------------
# TEST 8: Nonexistent confirmation code handled gracefully everywhere
# ---------------------------------------------------------------------------
def test_invalid_inputs_handled_gracefully():
    r1 = post("/api/cancel_appointment", {"confirmation_code": "SKR0000"})
    record("Cancel with bogus code -> clean 404, not 500", r1.status_code == 404, f"got {r1.status_code}")

    r2 = post("/api/reschedule_appointment", {"confirmation_code": "SKR0000", "new_slot_id": 1})
    record("Reschedule with bogus code -> clean 404, not 500", r2.status_code == 404, f"got {r2.status_code}")

    r3 = post("/api/book_appointment", {"slot_id": 99999999, "patient_name": "X", "patient_phone": "+910000000000"})
    record("Booking nonexistent slot_id -> clean 404, not 500", r3.status_code == 404, f"got {r3.status_code}")

    r4 = post("/api/find_slots", {"department": "Cardiology", "date": "not-a-date"})
    record("Malformed date -> clean 400, not 500", r4.status_code == 400, f"got {r4.status_code}")


# ---------------------------------------------------------------------------
# TEST 9: Timezone correctness -- caught as a real bug during dev, regression-guarded here
# ---------------------------------------------------------------------------
def test_timezone_is_ist():
    r = post("/api/find_slots", {"department": "Cardiology"})
    slots = r.json().get("slots", [])
    if not slots:
        record("Slot times carry +05:30 (IST) offset", False, "no slots to check")
        return
    all_ist = all(s["start_time"].endswith("+05:30") for s in slots)
    record("Slot times carry +05:30 (IST) offset, not UTC", all_ist, str(slots[0]["start_time"]) if not all_ist else "")


# ---------------------------------------------------------------------------
# TEST 10: Latency of each tool call -- a voice agent waiting >1.5s on a tool
# call creates an audible dead-air gap that breaks the illusion of a real
# conversation. We measure p50/p95 here as the backend's contribution to
# total round-trip latency (separate from STT/LLM/TTS latency, which is on
# Vapi's side and discussed in the README's latency section).
# ---------------------------------------------------------------------------
def test_tool_latency():
    timings = []
    for _ in range(10):
        t0 = time.time()
        post("/api/find_slots", {"department": "Cardiology"})
        timings.append(time.time() - t0)
    timings.sort()
    p50 = timings[len(timings) // 2]
    p95 = timings[int(len(timings) * 0.95) - 1]
    console.print(f"[cyan]find_slots latency -- p50: {p50*1000:.0f}ms, p95: {p95*1000:.0f}ms[/cyan]")
    record("find_slots p95 latency under 800ms", p95 < 0.8, f"p95={p95*1000:.0f}ms")


def main():
    console.rule("[bold]Backend Tool-Layer Eval[/bold]")
    test_health()
    test_real_data_present()
    test_find_slots_requires_filter()
    test_book_happy_path()
    test_concurrent_double_booking()
    test_reschedule_rules()
    test_cancel_rules()
    test_invalid_inputs_handled_gracefully()
    test_timezone_is_ist()
    test_tool_latency()

    console.rule("[bold]Summary[/bold]")
    table = Table()
    table.add_column("Test")
    table.add_column("Result")
    passed = 0
    for name, ok, detail in results:
        table.add_row(name, "[green]PASS[/green]" if ok else f"[red]FAIL[/red] ({detail})")
        passed += int(ok)
    console.print(table)
    console.print(f"\n[bold]{passed}/{len(results)} passed[/bold]")

    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
    