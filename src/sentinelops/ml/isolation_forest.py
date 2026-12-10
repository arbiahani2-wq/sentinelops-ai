import math
from collections.abc import Mapping, Sequence
from statistics import mean, median

from sklearn.ensemble import IsolationForest

from sentinelops.models.anomaly import (
    Anomaly,
    AnomalySeverity,
    DetectionMethod,
    ResourceType,
)
from sentinelops.models.detection import IsolationForestRule
from sentinelops.models.metrics import MetricsSnapshot

HistoryKey = tuple[ResourceType, str, str]
MetricHistory = Mapping[HistoryKey, Sequence[float]]


class IsolationForestDetector:
    def __init__(self, rules: Sequence[IsolationForestRule]) -> None:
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

                if rule.direction == "increase" and value <= baseline_mean:
                    continue
                if rule.direction == "decrease" and value >= baseline_mean:
                    continue

                # Important: the current observation is never used for training.
                training_data = [[sample] for sample in historical_values]
                current_data = [[value]]

                model = IsolationForest(
                    n_estimators=rule.n_estimators,
                    contamination=rule.contamination,
                    random_state=rule.random_state,
                    n_jobs=1,
                )

                model.fit(training_data)

                # Standard Isolation Forest prediction.
                prediction = int(model.predict(current_data)[0])

                # Compare the current isolation score with the historical baseline.
                historical_scores = [float(score) for score in model.score_samples(training_data)]
                current_score = float(model.score_samples(current_data)[0])
                historical_median_score = median(historical_scores)

                outside_historical_range = value < min(historical_values) or value > max(
                    historical_values
                )

                # Fallback for short, narrow univariate histories:
                # scores for values beyond the training range can saturate at
                # the score of an existing boundary observation.
                novel_outlier = (
                    outside_historical_range and current_score <= historical_median_score
                )

                if prediction != -1 and not novel_outlier:
                    continue

                decision_score = float(model.decision_function(current_data)[0])

                anomaly_score = max(
                    0.0,
                    -decision_score,
                    (historical_median_score - current_score if novel_outlier else 0.0),
                )

                reason = (
                    "new value outside the historical range"
                    if novel_outlier
                    else "anomalous isolation score"
                )

                anomalies.append(
                    Anomaly(
                        resource_type=rule.resource_type,
                        resource_name=resource_name,
                        metric_name=rule.metric_name,
                        observed_value=value,
                        expected_value=baseline_mean,
                        score=anomaly_score,
                        detection_method=DetectionMethod.ISOLATION_FOREST,
                        severity=AnomalySeverity.MEDIUM,
                        message=(
                            f"{rule.metric_name}={value} was identified "
                            f"by Isolation Forest ({reason}, "
                            f"score={anomaly_score:.4f})"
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
