"""Pydantic response models for doctor/department listing."""

from pydantic import BaseModel


class DoctorOut(BaseModel):
    id: int
    name: str
    title: str
    department: str
    sub_specialty: str | None = None


class DepartmentOut(BaseModel):
    id: int
    name: str