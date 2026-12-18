"""Read-only ORM mappings for ESS-Location's shared RBAC tables.

These classes map only the columns consumed by MO. The provider owns the
physical tables and their migrations; this application never writes to them.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.orm import Base


class RbacCapabilityGroup(Base):
    __tablename__ = "rbac_capability_groups"

    consumer_key: Mapped[str] = mapped_column(String(32), primary_key=True)
    group_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    semantic_version: Mapped[int] = mapped_column(Integer, primary_key=True)
    group_name: Mapped[str] = mapped_column(String(150))


class RbacPositionMapping(Base):
    __tablename__ = "rbac_position_mapping"

    consumer_key: Mapped[str] = mapped_column(String(32), primary_key=True)
    position_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, primary_key=True)
    group_key: Mapped[str] = mapped_column(String(64))
    semantic_version: Mapped[int] = mapped_column(Integer)
    state: Mapped[int] = mapped_column(Integer)
    effective_at: Mapped[datetime] = mapped_column(DateTime)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
