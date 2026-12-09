from datetime import datetime
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from sentinelops.models.anomaly import Anomaly
from sentinelops.models.metrics import MetricsSnapshot


class AnomalyDetectionReport(BaseModel):
    """Structured output produced by the Anomaly Detector agent."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    run_id: UUID = Field(default_factory=uuid4)
    agent_name: str = "anomaly_detector"

    execution_status: Literal["success", "degraded"] = "success"
    history_status: Literal["available", "empty", "not_configured", "unavailable"] = (
        "not_configured"
    )
    history_error: str | None = None

    started_at: datetime
    completed_at: datetime
    duration_ms: float = Field(ge=0)

    metrics_snapshot: MetricsSnapshot
    anomalies: list[Anomaly] = Field(default_factory=list)

    history_series_count: int = Field(default=0, ge=0)
    history_sample_count: int = Field(default=0, ge=0)
    history_series_quality: list[dict[str, str | int | float | bool | None]] = Field(
        default_factory=list
    )

    detector_statuses: dict[str, str] = Field(default_factory=dict)
    detector_errors: dict[str, str] = Field(default_factory=dict)

    @property
    def anomaly_count(self) -> int:
        return len(self.anomalies)

    @property
    def has_anomalies(self) -> bool:
        return bool(self.anomalies)
