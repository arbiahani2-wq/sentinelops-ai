import math
from collections.abc import Mapping, Sequence
from statistics import mean, stdev

from sentinelops.models.anomaly import (
    Anomaly,
    AnomalySeverity,
    DetectionMethod,
    ResourceType,
)
from sentinelops.models.detection import ZScoreRule
from sentinelops.models.metrics import MetricsSnapshot

HistoryKey = tuple[ResourceType, str, str]
MetricHistory = Mapping[HistoryKey, Sequence[float]]


class ZScoreDetector:
    def __init__(self, rules: Sequence[ZScoreRule]) -> None:
        self._rules = tuple(rules)

    def detect(
        self,
        snapshot: MetricsSnapshot,
        history: MetricHistory,
    ) -> list[Anomaly]:
        anomalies = []

        for rule in self._rules:
            if not rule.enabled:
                continue

            resources = self._get_resources(snapshot, rule.resource_type)

            for resource_name, metrics in resources.items():
                observed_value = getattr(metrics, rule.metric_name, None)

                if observed_value is None:
                    continue

                try:
                    value = float(observed_value)
                except (TypeError, ValueError, OverflowError):
                    continue

                if not math.isfinite(value):
                    continue

                history_key = (
                    rule.resource_type,
                    resource_name,
                    rule.metric_name,
                )

                historical_values = self._get_valid_history(history.get(history_key, []))

                if len(historical_values) < rule.min_samples:
                    continue

                historical_mean = mean(historical_values)
                if rule.direction == "increase" and value <= historical_mean:
                    continue
                if rule.direction == "decrease" and value >= historical_mean:
                    continue

                historical_std = stdev(historical_values)

                if historical_std == 0:
                    continue

                z_score = (value - historical_mean) / historical_std

                if abs(z_score) <= rule.z_score_threshold:
                    continue

                boundary = historical_mean + math.copysign(
                    rule.z_score_threshold * historical_std,
                    z_score,
                )

                anomalies.append(
                    Anomaly(
                        resource_type=rule.resource_type,
                        resource_name=resource_name,
                        metric_name=rule.metric_name,
                        observed_value=value,
                        expected_value=historical_mean,
                        threshold_value=boundary,
                        score=abs(z_score),
                        detection_method=DetectionMethod.Z_SCORE,
                        severity=AnomalySeverity.MEDIUM,
                        message=(
                            f"{rule.metric_name}={value} is statistically "
                            f"anomalous (Z-score={z_score:.2f}, "
                            f"threshold={rule.z_score_threshold})"
                        ),
                    )
                )

        return anomalies

    @staticmethod
    def _get_valid_history(values: Sequence[float]) -> list[float]:
        valid_values = []

        for sample in values:
            try:
                value = float(sample)
            except (TypeError, ValueError, OverflowError):
                continue

            if math.isfinite(value):
                valid_values.append(value)

        return valid_values

    @staticmethod
    def _get_resources(snapshot, resource_type):
        if resource_type == ResourceType.CONTAINER:
            return snapshot.containers

        if resource_type == ResourceType.SERVICE:
            return snapshot.services

        return {}
