"""
Conflict service: the ONLY place in the codebase that should claim a slot.

This isolates the row-locking logic (SELECT ... FOR UPDATE) that prevents two
simultaneous callers from booking the same appointment slot. Verified under a
15-way concurrent load test -- see evaluation/test_booking_flow.py.

Why this is its own module rather than inline in booking_service.py: it's the
single highest-stakes piece of logic in the whole system (a bug here means
real double-bookings), so it gets to be small, isolated, and easy to audit on
its own.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.database.models import Slot


class SlotNotFoundError(Exception):
    pass


class SlotUnavailableError(Exception):
    """Slot exists but is not status='open' (already booked/held/blocked)."""


def claim_slot(db: Session, slot_id: int) -> Slot:
    """
    Locks and claims an open slot atomically. Must be called inside a
    transaction that the caller commits (or rolls back) -- this function
    flips status to 'booked' but does not commit, so the caller can do the
    rest of the booking (create Patient/Appointment rows) in the same
    transaction and have it all succeed or fail together.
    """
    slot = db.query(Slot).filter(Slot.id == slot_id).with_for_update().first()
    if not slot:
        raise SlotNotFoundError(f"Slot {slot_id} not found")
    if slot.status != "open":
        raise SlotUnavailableError(f"Slot {slot_id} is not open (status={slot.status!r})")

    slot.status = "booked"
    return slot


def release_slot(db: Session, slot_id: int) -> Slot:
    """Reopens a slot (used on cancel, and on the old slot during reschedule)."""
    slot = db.query(Slot).filter(Slot.id == slot_id).with_for_update().first()
    if not slot:
        raise SlotNotFoundError(f"Slot {slot_id} not found")
    slot.status = "open"
    return slot