"""Internal event input and read response for MO workflow history."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class MoWorkflowEventCreate(BaseModel):
    """Server-generated event facts; never accept these from an untrusted client."""

    model_config = ConfigDict(extra="forbid")

    mo_daily_transaction_id: int = Field(gt=0)
    actor_employee_code: str = Field(min_length=6, max_length=6)
    actor_position_id: int | None = Field(default=None, gt=0)
    actor_position_name: str | None = Field(default=None, max_length=150)
    actor_group_key: str | None = Field(default=None, max_length=64)
    actor_group_name: str | None = Field(default=None, max_length=150)
    actor_status: str = Field(min_length=1, max_length=32)
    request_group_key: str | None = Field(default=None, max_length=64)
    request_group_name: str | None = Field(default=None, max_length=150)
    request_status: str | None = Field(default=None, max_length=32)


class MoWorkflowEventRead(MoWorkflowEventCreate):
    model_config = ConfigDict(from_attributes=True)

    event_id: int = Field(gt=0)
    occurred_at: datetime


