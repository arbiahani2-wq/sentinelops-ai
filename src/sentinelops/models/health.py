from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class HealthStatus(StrEnum):
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"
    UNKNOWN = "unknown"


class HealthCheck(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: HealthStatus = HealthStatus.UNKNOWN
    message: str | None = None
    checked_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    details: dict[str, str | int | float | bool | None] = Field(default_factory=dict)


class HealthSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    collected_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    overall_status: HealthStatus = HealthStatus.UNKNOWN
    components: dict[str, HealthCheck] = Field(default_factory=dict)
