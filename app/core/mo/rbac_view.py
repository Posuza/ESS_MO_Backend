"""Read-only lookup of ESS-Location's current position capability mapping."""

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.models.positions import Position
from app.models.fields import FieldModel
from app.models.departments import Department
from app.models.divisions import Division
from app.models.rbac import RbacCapabilityGroup, RbacPositionMapping


MO_VIEW_SCOPE_BY_GROUP = {
    "EXECUTIVE": "FIELD_ONLY",
    "REGIONAL_DIRECTOR": "DEPARTMENT_ONLY",
    "DISTRICT_MANAGER": "DIVISION_ONLY",
}


def current_group_key(db: Session, employee) -> str | None:
    """Return one valid current group, or deny ambiguous/missing mappings."""
    if not employee.is_active or employee.position_id is None:
        return None
    mapping = RbacPositionMapping
    group = RbacCapabilityGroup
    stmt = (
        select(mapping.group_key)
        .join(
            group,
            and_(
                group.consumer_key == mapping.consumer_key,
                group.group_key == mapping.group_key,
                group.semantic_version == mapping.semantic_version,
            ),
        )
        .join(Position, Position.position_id == mapping.position_id)
        .where(
            mapping.consumer_key == "PRMS",
            mapping.semantic_version == 1,
            mapping.position_id == employee.position_id,
            mapping.state == 1,
            mapping.ended_at.is_(None),
            mapping.effective_at <= func.current_timestamp(),
            Position.is_active.is_(True),
        )
        .limit(2)
    )
    groups = db.execute(stmt).scalars().all()
    if len(groups) != 1:
        return None
    group_key = groups[0]
    # MySQL can return this provider-owned VARCHAR column as bytes.
    return group_key.decode("utf-8") if isinstance(group_key, bytes) else group_key


def current_view_scope(db: Session, employee) -> str | None:
    """Grant a view scope only when its organization chain is active."""
    scope = MO_VIEW_SCOPE_BY_GROUP.get(current_group_key(db, employee))
    if scope is None or employee.field_id is None:
        return None
    active_field = db.scalar(
        select(FieldModel.field_id).where(
            FieldModel.field_id == employee.field_id,
            FieldModel.is_active.is_(True),
        )
    )
    if active_field is None:
        return None
    if scope == "FIELD_ONLY":
        return scope

    if employee.department_id is None:
        return None
    active_department = db.scalar(
        select(Department.department_id).where(
            Department.department_id == employee.department_id,
            Department.field_id == employee.field_id,
            Department.is_active.is_(True),
        )
    )
    if active_department is None:
        return None
    if scope == "DEPARTMENT_ONLY":
        return scope

    if not employee.division_id:
        return None
    active_division = db.scalar(
        select(Division.division_id).where(
            Division.division_id == employee.division_id,
            Division.department_id == employee.department_id,
            Division.field_id == employee.field_id,
            Division.is_active.is_(True),
        )
    )
    return scope if active_division is not None else None
