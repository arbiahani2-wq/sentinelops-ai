import tomllib
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from sentinelops.models.detection import (
    EWMARule,
    IsolationForestRule,
    ThresholdRule,
    ZScoreRule,
)

DEFAULT_RULES_PATH = Path(__file__).resolve().parents[3] / "config" / "detection_rules.toml"


class RulesLoaderError(Exception):
    """Raised when detection rules cannot be loaded or validated."""


class DetectionRules(BaseModel):
    """Validated configuration for all anomaly detection methods."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    version: int = Field(default=1, ge=1)
    threshold_rules: tuple[ThresholdRule, ...] = ()
    zscore_rules: tuple[ZScoreRule, ...] = ()
    ewma_rules: tuple[EWMARule, ...] = ()
    isolation_forest_rules: tuple[IsolationForestRule, ...] = ()


class DetectionRulesLoader:
    """Load and validate detection rules from a TOML file."""

    def __init__(self, path: str | Path | None = None) -> None:
        self.path = Path(path) if path is not None else DEFAULT_RULES_PATH

    def load(self) -> DetectionRules:
        try:
            with self.path.open("rb") as file:
                data = tomllib.load(file)
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise RulesLoaderError(f"Could not read detection rules from {self.path}.") from exc

        try:
            return DetectionRules.model_validate(data)
        except ValidationError as exc:
            raise RulesLoaderError(f"Invalid detection rules in {self.path}.") from exc
