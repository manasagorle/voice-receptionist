"""HTTP layer for department/doctor listing. Thin -- just queries, no business logic to speak of."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.database.models import Department, Doctor

router = APIRouter()


@router.get("/departments")
def list_departments(db: Session = Depends(get_db)):
    depts = db.query(Department).all()
    return [{"id": d.id, "name": d.name} for d in depts]


@router.get("/doctors")
def list_doctors(department: str | None = None, db: Session = Depends(get_db)):
    q = db.query(Doctor, Department).join(Department, Doctor.department_id == Department.id)
    if department:
        q = q.filter(Department.name.ilike(f"%{department}%"))
    rows = q.all()
    return [
        {
            "id": doc.id,
            "name": doc.name,
            "title": doc.title,
            "department": dept.name,
            "sub_specialty": doc.sub_specialty,
        }
        for doc, dept in rows
    ]