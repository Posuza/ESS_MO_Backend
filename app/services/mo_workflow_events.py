"""Internal workflow event snapshots, written with the report transaction."""

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.mo.config import get_group_key_for_rank
from app.core.mo.rbac_view import current_group_key
from app.core.mo.workflow_status import WORKFLOW_RETURNED_TO, WORKFLOW_WAITING, split_workflow_status
from app.models.employees import Employee
from app.models.mo_daily_transactions import MoDailyTransaction
from app.models.mo_workflow_events import MoWorkflowEvent
from app.models.positions import Position
from app.models.rbac import RbacCapabilityGroup


def _group_name(db: Session, group_key: str) -> str:
    name = db.scalar(
        select(RbacCapabilityGroup.group_name).where(
            RbacCapabilityGroup.consumer_key == "PRMS",
            RbacCapabilityGroup.semantic_version == 1,
            RbacCapabilityGroup.group_key == group_key,
        )
    )
    if name is None:
        raise HTTPException(status_code=403, detail="RBAC group is not available")
    return name


def record_workflow_event(
    db: Session,
    report: MoDailyTransaction,
    actor: Employee,
    action: str,
) -> None:
    """Snapshot real identities and the next requested group; caller commits."""
    actor_group_key = current_group_key(db, actor)
    if actor_group_key not in {"REGIONAL_DIRECTOR", "DISTRICT_MANAGER"}:
        raise HTTPException(status_code=403, detail="MO workflow group is not supported")
    position_name = db.scalar(
        select(Position.position_name).where(Position.position_id == actor.position_id)
    )
    if position_name is None:
        raise HTTPException(status_code=403, detail="Actor position is not available")

    rank, state = split_workflow_status(report.workflow_status)
    request_group_key = (
        get_group_key_for_rank(rank)
        if state in {WORKFLOW_WAITING, WORKFLOW_RETURNED_TO}
        else None
    )
    actor_status = (
        f"{actor_group_key}_SENT_BACK"
        if action == "SENT_BACK"
        else f"{action}_{actor_group_key}"
    )
    db.add(
        MoWorkflowEvent(
            mo_daily_transaction_id=report.mo_daily_transaction_id,
            actor_employee_code=actor.employee_code,
            actor_position_id=actor.position_id,
            actor_position_name=position_name,
            actor_group_key=actor_group_key,
            actor_group_name=_group_name(db, actor_group_key),
            actor_status=actor_status,
            request_group_key=request_group_key,
            request_group_name=(
                _group_name(db, request_group_key) if request_group_key else None
            ),
            request_status=(
                f"{state}_{request_group_key}" if request_group_key else None
            ),
        )
    )
