from __future__ import annotations

from dataclasses import dataclass


ACCESS_FIELD_ONLY = "FIELD_ONLY"
ACCESS_DEPARTMENT_ONLY = "DEPARTMENT_ONLY"
ACCESS_DIVISION_ONLY = "DIVISION_ONLY"
ACCESS_OWN_ONLY = "OWN_ONLY"


@dataclass(frozen=True)
class MoWorkflowGroupRank:
    group_key: str
    rank_level: int
    rank_code: str
    rank_name: str


MO_WORKFLOW_GROUP_RANKS: tuple[MoWorkflowGroupRank, ...] = (
    MoWorkflowGroupRank("REGIONAL_DIRECTOR", 1, "DIRECTOR", "ผู้อำนวยการ"),
    MoWorkflowGroupRank("DISTRICT_MANAGER", 2, "MANAGER", "ผู้จัดการ"),
)


def get_workflow_rank(group_key: str | None) -> str | None:
    return next(
        (rank.rank_code for rank in MO_WORKFLOW_GROUP_RANKS if rank.group_key == group_key),
        None,
    )


def get_group_key_for_rank(rank_code: str | None) -> str | None:
    return next(
        (rank.group_key for rank in MO_WORKFLOW_GROUP_RANKS if rank.rank_code == rank_code),
        None,
    )


def get_rank_label(rank_code: str | None) -> str:
    normalized_rank = (rank_code or "").strip().upper()
    rank = next(
        (item for item in MO_WORKFLOW_GROUP_RANKS if item.rank_code == normalized_rank),
        None,
    )
    return rank.rank_name if rank else "ตำแหน่งอื่น"


def get_workflow_ranks() -> list[str]:
    ranks: dict[str, int] = {}
    for item in MO_WORKFLOW_GROUP_RANKS:
        ranks[item.rank_code] = item.rank_level
    return [
        rank_code
        for rank_code, _rank_level in sorted(
            ranks.items(), key=lambda item: item[1], reverse=True
        )
    ]


def get_employee_access_level(employee, db) -> str:
    """Resolve MO view scope from the current ESS-Location capability group."""
    from app.core.mo.rbac_view import current_view_scope

    return current_view_scope(db, employee) or ACCESS_OWN_ONLY
