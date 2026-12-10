from datetime import datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from sentinelops.models.anomaly import ResourceType


class DiagnosticConfidence(StrEnum):
    """Qualitative confidence assigned to a diagnostic hypothesis."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class DiagnosticEvidenceSource(StrEnum):
    """Origin of an observation used during diagnosis."""

    ANOMALY = "anomaly"
    METRIC = "metric"
    HEALTH = "health"


class DiagnosticEvidence(BaseModel):
    """A factual observation supporting or contradicting a hypothesis."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    source: DiagnosticEvidenceSource
    description: str = Field(min_length=1)

    resource_type: ResourceType | None = None
    resource_name: str | None = Field(default=None, min_length=1)
    metric_name: str | None = Field(default=None, min_length=1)

    anomaly_id: UUID | None = None
    observed_value: str | int | float | bool | None = None

    # None means the observation has not yet been classified against a hypothesis.
    supports_hypothesis: bool | None = None

    details: dict[str, str | int | float | bool | None] = Field(
        default_factory=dict
    )


class IncidentHypothesis(BaseModel):
    """A possible explanation for one or more observed symptoms."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    hypothesis_id: UUID = Field(default_factory=uuid4)

    # Stable identifier used by deterministic diagnostic rules.
    # Example: MEMORY_PRESSURE
    code: str = Field(min_length=1)

    title: str = Field(min_length=1)
    summary: str = Field(min_length=1)

    confidence: DiagnosticConfidence

    affected_resources: list[str] = Field(default_factory=list)
    anomaly_ids: list[UUID] = Field(default_factory=list)

    evidence: list[DiagnosticEvidence] = Field(min_length=1)

    missing_information: list[str] = Field(default_factory=list)
    recommended_checks: list[str] = Field(default_factory=list)


class DiagnosticReport(BaseModel):
    """Structured output produced by the Diagnostician agent."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    run_id: UUID = Field(default_factory=uuid4)
    agent_name: str = "diagnostician"

    # Links this diagnosis to the Agent 1 execution.
    source_run_id: UUID

    execution_status: Literal["success", "degraded"] = "success"

    diagnostic_status: Literal[
        "findings",
        "no_anomalies",
        "inconclusive",
    ] = "no_anomalies"

    health_status: Literal[
        "available",
        "not_configured",
        "unavailable",
    ] = "not_configured"

    health_error: str | None = None

    started_at: datetime
    completed_at: datetime
    duration_ms: float = Field(ge=0)

    anomaly_count: int = Field(ge=0)
    hypotheses: list[IncidentHypothesis] = Field(default_factory=list)
