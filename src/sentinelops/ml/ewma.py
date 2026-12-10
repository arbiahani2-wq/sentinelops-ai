import math
from collections.abc import Mapping, Sequence
from statistics import mean, stdev

from sentinelops.models.anomaly import (
    Anomaly,
    AnomalySeverity,
    DetectionMethod,
    ResourceType,
)
from sentinelops.models.detection import EWMARule
from sentinelops.models.metrics import MetricsSnapshot

HistoryKey = tuple[ResourceType, str, str]
MetricHistory = Mapping[HistoryKey, Sequence[float]]


class EWMADetector:
    def __init__(self, rules: Sequence[EWMARule]) -> None:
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

                value = float(observed_value)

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

                baseline_mean = mean(historical_values)
                baseline_std = stdev(historical_values)

                if baseline_std == 0:
                    continue

                # Initialize EWMA from the oldest historical observation.
                ewma = historical_values[0]

                # Process historical observations chronologically.
                for sample in historical_values[1:]:
                    ewma = rule.alpha * sample + (1 - rule.alpha) * ewma

                # Incorporate the current observation.
                ewma = rule.alpha * value + (1 - rule.alpha) * ewma

                sample_count = len(historical_values) + 1

                # Statistical standard deviation of the EWMA statistic.
                ewma_std = baseline_std * math.sqrt(
                    rule.alpha / (2 - rule.alpha) * (1 - (1 - rule.alpha) ** (2 * sample_count))
                )

                if ewma_std == 0 or not math.isfinite(ewma_std):
                    continue

                # The current observation must also match the configured direction.
                if rule.direction == "increase" and value <= baseline_mean:
                    continue
                if rule.direction == "decrease" and value >= baseline_mean:
                    continue

                deviation = ewma - baseline_mean
                if rule.direction == "increase" and deviation <= 0:
                    continue
                if rule.direction == "decrease" and deviation >= 0:
                    continue

                score = abs(deviation) / ewma_std

                if score <= rule.deviation_threshold:
                    continue

                boundary = baseline_mean + math.copysign(
                    rule.deviation_threshold * ewma_std,
                    deviation,
                )

                anomalies.append(
                    Anomaly(
                        resource_type=rule.resource_type,
                        resource_name=resource_name,
                        metric_name=rule.metric_name,
                        observed_value=value,
                        expected_value=baseline_mean,
                        threshold_value=boundary,
                        score=score,
                        detection_method=DetectionMethod.EWMA,
                        severity=AnomalySeverity.MEDIUM,
                        message=(
                            f"{rule.metric_name}={value} shows an EWMA "
                            f"deviation (EWMA={ewma:.2f}, "
                            f"score={score:.2f})"
                        ),
                    )
                )

        return anomalies

    @staticmethod
    def _get_valid_history(
        values: Sequence[float],
    ) -> list[float]:
        valid_values = []

        for sample in values:
            try:
                value = float(sample)
            except (TypeError, ValueError):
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
