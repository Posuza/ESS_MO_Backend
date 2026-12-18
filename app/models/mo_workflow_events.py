"""MO workflow history, with actor and recipient snapshots per event."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Index, Integer, String, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.orm import Base


class MoWorkflowEvent(Base):
    __tablename__ = "mo_workflow_events"
    __table_args__ = (
        Index(
            "ix_mo_workflow_events_mo_daily_transaction_id_event_id",
            "mo_daily_transaction_id",
            "event_id",
        ),
    )

    event_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # No foreign key: the report service will explicitly delete events with a report.
    mo_daily_transaction_id: Mapped[int] = mapped_column(Integer, nullable=False)
    actor_employee_code: Mapped[str] = mapped_column(String(6), nullable=False)
    actor_position_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    actor_position_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    actor_group_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    actor_group_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    actor_status: Mapped[str] = mapped_column(String(32), nullable=False)
    request_group_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    request_group_name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    request_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime,
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )
