from typing import List

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.mo.config import (
    ACCESS_DEPARTMENT_ONLY,
    ACCESS_DIVISION_ONLY,
    ACCESS_FIELD_ONLY,
    get_employee_access_level,
)
from app.models.departments import Department
from app.models.divisions import Division
from app.models.employees import Employee


class MoWorkplaceService:
    """Queries for the workplace organization hierarchy."""

    @staticmethod
    def list_divisions(
        db: Session,
        department_id: int,
        field_id: int | None = None,
        current_employee: Employee | None = None,
    ) -> List[Division]:
        stmt = select(Division).where(
            Division.is_active,
            Division.department_id == department_id,
        )

        if field_id is not None:
            stmt = stmt.where(Division.field_id == field_id)

        level = get_employee_access_level(current_employee, db)
        if level == ACCESS_FIELD_ONLY:
            stmt = stmt.where(Division.field_id == current_employee.field_id)
        elif level in {ACCESS_DEPARTMENT_ONLY, ACCESS_DIVISION_ONLY}:
            stmt = stmt.where(Division.department_id == current_employee.department_id)
            if level == ACCESS_DIVISION_ONLY:
                stmt = stmt.where(Division.division_id == current_employee.division_id)
        else:
            raise HTTPException(status_code=403, detail="MO access denied")

        stmt = stmt.order_by(Division.division_name)
        return list(db.execute(stmt).scalars().all())

    @staticmethod
    def list_departments_by_field(
        db: Session,
        field_id: int,
        current_employee: Employee,
    ) -> List[Department]:
        level = get_employee_access_level(current_employee, db)
        if level == ACCESS_FIELD_ONLY:
            if field_id != current_employee.field_id:
                raise HTTPException(status_code=403, detail="MO field access denied")
        elif level in {ACCESS_DEPARTMENT_ONLY, ACCESS_DIVISION_ONLY}:
            if field_id != current_employee.field_id:
                raise HTTPException(status_code=403, detail="MO field access denied")
        else:
            raise HTTPException(status_code=403, detail="MO access denied")
        stmt = (
            select(Department)
            .where(
                Department.is_active,
                Department.field_id == field_id,
            )
            .order_by(Department.department_name)
        )
        if level != ACCESS_FIELD_ONLY:
            stmt = stmt.where(Department.department_id == current_employee.department_id)
        return list(db.execute(stmt).scalars().all())
