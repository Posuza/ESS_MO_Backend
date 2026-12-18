"""Read-only data shapes for the shared RBAC contract."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class RbacCapabilityGroupRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    consumer_key: str
    group_key: str
    semantic_version: int
    group_name: str


class RbacPositionMappingRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    consumer_key: str
    position_id: int
    revision: int
    group_key: str
    semantic_version: int
    state: int
    effective_at: datetime
    ended_at: datetime | None
