from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from sentinelops.models.anomaly import ResourceType


class ThresholdOperator(StrEnum):
    GREATER_THAN = "greater_than"
    LESS_THAN = "less_than"


class ThresholdRule(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        allow_inf_nan=False,
        frozen=True,
    )

    resource_type: ResourceType
    metric_name: str = Field(min_length=1)

    warning_threshold: float
    critical_threshold: float

    operator: ThresholdOperator = ThresholdOperator.GREATER_THAN
    enabled: bool = True

    @model_validator(mode="after")
    def validate_threshold_order(self):
        if self.operator == ThresholdOperator.GREATER_THAN:
            if self.critical_threshold <= self.warning_threshold:
                raise ValueError("Critical threshold must be greater than warning threshold")

        elif self.operator == ThresholdOperator.LESS_THAN:
            if self.critical_threshold >= self.warning_threshold:
                raise ValueError("Critical threshold must be less than warning threshold")

        return self


class ZScoreRule(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        allow_inf_nan=False,
        frozen=True,
    )

    resource_type: ResourceType
    metric_name: str = Field(min_length=1)

    z_score_threshold: float = Field(default=3.0, gt=0)
    min_samples: int = Field(default=10, ge=2)

    direction: Literal["increase", "decrease", "both"] = "both"

    enabled: bool = True


class EWMARule(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        allow_inf_nan=False,
        frozen=True,
    )

    resource_type: ResourceType
    metric_name: str = Field(min_length=1)

    alpha: float = Field(default=0.3, gt=0, le=1)
    deviation_threshold: float = Field(default=3.0, gt=0)
    min_samples: int = Field(default=10, ge=2)

    direction: Literal["increase", "decrease", "both"] = "both"

    enabled: bool = True


class IsolationForestRule(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        allow_inf_nan=False,
        frozen=True,
    )

    resource_type: ResourceType
    metric_name: str = Field(min_length=1)

    contamination: float = Field(default=0.05, gt=0, le=0.5)
    n_estimators: int = Field(default=100, ge=10)
    min_samples: int = Field(default=20, ge=2)
    random_state: int = 42

    direction: Literal["increase", "decrease", "both"] = "both"

    enabled: bool = True
