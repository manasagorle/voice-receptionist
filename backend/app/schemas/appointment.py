"""Pydantic request models for appointment search/booking/reschedule/cancel/lookup."""

from pydantic import BaseModel, Field


class FindSlotsRequest(BaseModel):
    department: str | None = Field(None, description="Department name, e.g. 'Cardiology'")
    doctor_name: str | None = Field(None, description="Doctor name if patient asked for someone specific")
    date: str | None = Field(None, description="YYYY-MM-DD. If omitted, searches the next 14 days")
    time_of_day: str | None = Field(None, description="'morning' | 'afternoon' | 'evening' | None")


class BookAppointmentRequest(BaseModel):
    slot_id: int
    patient_name: str
    patient_phone: str
    reason: str | None = None


class RescheduleRequest(BaseModel):
    confirmation_code: str
    new_slot_id: int


class CancelRequest(BaseModel):
    confirmation_code: str


class LookupRequest(BaseModel):
    confirmation_code: str | None = None
    patient_phone: str | None = None