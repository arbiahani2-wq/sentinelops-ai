import math
from collections.abc import Sequence

from sentinelops.models.anomaly import (
    Anomaly,
    AnomalySeverity,
    DetectionMethod,
    ResourceType,
)
from sentinelops.models.detection import (
    ThresholdOperator,
    ThresholdRule,
)
from sentinelops.models.metrics import MetricsSnapshot


class ThresholdDetector:
    def __init__(self, rules: Sequence[ThresholdRule]) -> None:
        self._rules = tuple(rules)

    def detect(self, snapshot: MetricsSnapshot) -> list[Anomaly]:
        anomalies = []

        for rule in self._rules:
            if not rule.enabled:
                continue

            resources = self._get_resources(snapshot, rule.resource_type)

            for resource_name, metrics in resources.items():
                observed_value = getattr(metrics, rule.metric_name, None)

                if observed_value is None:
                    continue

                value = float(observed_value)

                if not math.isfinite(value):
                    continue

                result = self._evaluate(value, rule)

                if result is None:
                    continue

                severity, threshold = result

                anomalies.append(
                    Anomaly(
                        resource_type=rule.resource_type,
                        resource_name=resource_name,
                        metric_name=rule.metric_name,
                        observed_value=value,
                        threshold_value=threshold,
                        detection_method=DetectionMethod.THRESHOLD,
                        severity=severity,
                        message=(
                            f"{rule.metric_name}={value} crossed "
                            f"{severity.value} threshold {threshold}"
                        ),
                    )
                )

        return anomalies

    @staticmethod
    def _get_resources(snapshot, resource_type):
        if resource_type == ResourceType.CONTAINER:
            return snapshot.containers

        if resource_type == ResourceType.SERVICE:
            return snapshot.services

        # System-level metrics are not available in MetricsSnapshot yet.
        return {}

    @staticmethod
    def _evaluate(value, rule):
        if rule.operator == ThresholdOperator.GREATER_THAN:
            if value > rule.critical_threshold:
                return AnomalySeverity.CRITICAL, rule.critical_threshold

            if value > rule.warning_threshold:
                return AnomalySeverity.MEDIUM, rule.warning_threshold

        elif rule.operator == ThresholdOperator.LESS_THAN:
            if value < rule.critical_threshold:
                return AnomalySeverity.CRITICAL, rule.critical_threshold

            if value < rule.warning_threshold:
                return AnomalySeverity.MEDIUM, rule.warning_threshold

        return None
