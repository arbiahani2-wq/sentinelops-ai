from collections.abc import Mapping, Sequence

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


class AnomalyDetectionEngine:
    def __init__(
        self,
        threshold_rules: Sequence[ThresholdRule] = (),
        zscore_rules: Sequence[ZScoreRule] = (),
        ewma_rules: Sequence[EWMARule] = (),
        isolation_forest_rules: Sequence[IsolationForestRule] = (),
    ) -> None:
        self._threshold_detector = ThresholdDetector(threshold_rules)
        self._zscore_detector = ZScoreDetector(zscore_rules)
        self._ewma_detector = EWMADetector(ewma_rules)
        self._isolation_forest_detector = IsolationForestDetector(isolation_forest_rules)

    def detect(
        self,
        snapshot: MetricsSnapshot,
        history: MetricHistory | None = None,
    ) -> list[Anomaly]:
        metric_history = history or {}

        anomalies = []

        anomalies.extend(self._threshold_detector.detect(snapshot))
        anomalies.extend(self._zscore_detector.detect(snapshot, metric_history))
        anomalies.extend(self._ewma_detector.detect(snapshot, metric_history))
        anomalies.extend(self._isolation_forest_detector.detect(snapshot, metric_history))

        return sorted(
            anomalies,
            key=lambda anomaly: (
                anomaly.resource_type.value,
                anomaly.resource_name,
                anomaly.metric_name,
                anomaly.detection_method.value,
            ),
        )
