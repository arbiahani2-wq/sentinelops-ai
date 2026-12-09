from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from sentinelops.ml.ewma import EWMADetector
from sentinelops.ml.isolation_forest import IsolationForestDetector
from sentinelops.ml.threshold import ThresholdDetector
from sentinelops.ml.zscore import ZScoreDetector
from sentinelops.models.anomaly import Anomaly, ResourceType
from sentinelops.models.detection import (
    EWMARule,
    IsolationForestRule,
    ThresholdRule,
    ZScoreRule,
)
from sentinelops.models.metrics import MetricsSnapshot

HistoryKey = tuple[ResourceType, str, str]
MetricHistory = Mapping[HistoryKey, Sequence[float]]


@dataclass(frozen=True)
class DetectionExecution:
    """Detailed outcome of an anomaly detection execution."""

    anomalies: list[Anomaly]
    detector_statuses: dict[str, str]
    detector_errors: dict[str, str]


class AnomalyDetectionEngine:
    def __init__(
        self,
        threshold_rules: Sequence[ThresholdRule] = (),
        zscore_rules: Sequence[ZScoreRule] = (),
        ewma_rules: Sequence[EWMARule] = (),
        isolation_forest_rules: Sequence[IsolationForestRule] = (),
    ) -> None:
        threshold_rules = tuple(threshold_rules)
        zscore_rules = tuple(zscore_rules)
        ewma_rules = tuple(ewma_rules)
        isolation_forest_rules = tuple(isolation_forest_rules)

        self._enabled = {
            "threshold": any(rule.enabled for rule in threshold_rules),
            "z_score": any(rule.enabled for rule in zscore_rules),
            "ewma": any(rule.enabled for rule in ewma_rules),
            "isolation_forest": any(rule.enabled for rule in isolation_forest_rules),
        }

        self._threshold_detector = ThresholdDetector(threshold_rules)
        self._zscore_detector = ZScoreDetector(zscore_rules)
        self._ewma_detector = EWMADetector(ewma_rules)
        self._isolation_forest_detector = IsolationForestDetector(isolation_forest_rules)

    def detect(
        self,
        snapshot: MetricsSnapshot,
        history: MetricHistory | None = None,
    ) -> list[Anomaly]:
        """Backward-compatible API returning only detected anomalies."""
        return self.detect_with_status(snapshot, history).anomalies

    def detect_with_status(
        self,
        snapshot: MetricsSnapshot,
        history: MetricHistory | None = None,
    ) -> DetectionExecution:
        """Run enabled detectors independently and preserve partial results."""

        metric_history = history or {}
        anomalies: list[Anomaly] = []
        statuses: dict[str, str] = {}
        errors: dict[str, str] = {}

        detectors = [
            ("threshold", self._threshold_detector, False),
            ("z_score", self._zscore_detector, True),
            ("ewma", self._ewma_detector, True),
            ("isolation_forest", self._isolation_forest_detector, True),
        ]

        for name, detector, requires_history in detectors:
            if not self._enabled[name]:
                statuses[name] = "disabled"
                continue

            if requires_history and not metric_history:
                statuses[name] = "skipped_no_history"
                continue

            try:
                if requires_history:
                    detected = detector.detect(snapshot, metric_history)
                else:
                    detected = detector.detect(snapshot)
            except Exception as exc:
                statuses[name] = "failed"
                errors[name] = f"{type(exc).__name__}: {exc}"
                continue

            statuses[name] = "success"
            anomalies.extend(detected)

        anomalies.sort(
            key=lambda anomaly: (
                anomaly.resource_type.value,
                anomaly.resource_name,
                anomaly.metric_name,
                anomaly.detection_method.value,
            )
        )

        return DetectionExecution(
            anomalies=anomalies,
            detector_statuses=statuses,
            detector_errors=errors,
        )
