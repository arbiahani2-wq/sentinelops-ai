from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field


class AnomalySeverity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class DetectionMethod(StrEnum):
    THRESHOLD = "threshold"
    Z_SCORE = "z_score"
    EWMA = "ewma"
    ISOLATION_FOREST = "isolation_forest"


class ResourceType(StrEnum):
    CONTAINER = "container"
    SERVICE = "service"
    SYSTEM = "system"


class Anomaly(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        allow_inf_nan=False,
    )

    anomaly_id: UUID = Field(default_factory=uuid4)
    detected_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    resource_type: ResourceType
    resource_name: str = Field(min_length=1)
    metric_name: str = Field(min_length=1)

    observed_value: float
    expected_value: float | None = None
    threshold_value: float | None = None
    score: float | None = None

    detection_method: DetectionMethod
    severity: AnomalySeverity
    message: str = Field(min_length=1)
