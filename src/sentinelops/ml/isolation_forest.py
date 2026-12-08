import math
from collections.abc import Mapping, Sequence
from statistics import mean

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

                # Include the current observation in the detection batch.
                training_data = [[sample] for sample in historical_values]
                training_data.append([value])

                model = IsolationForest(
                    n_estimators=rule.n_estimators,
                    contamination=rule.contamination,
                    random_state=rule.random_state,
                    n_jobs=1,
                )

                model.fit(training_data)

                prediction = int(model.predict([[value]])[0])

                if prediction != -1:
                    continue

                decision_score = float(model.decision_function([[value]])[0])

                anomalies.append(
                    Anomaly(
                        resource_type=rule.resource_type,
                        resource_name=resource_name,
                        metric_name=rule.metric_name,
                        observed_value=value,
                        expected_value=mean(historical_values),
                        score=-decision_score,
                        detection_method=DetectionMethod.ISOLATION_FOREST,
                        severity=AnomalySeverity.HIGH,
                        message=(
                            f"{rule.metric_name}={value} was identified "
                            f"as an outlier by Isolation Forest "
                            f"(score={-decision_score:.4f})"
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
            except TypeError, ValueError:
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
